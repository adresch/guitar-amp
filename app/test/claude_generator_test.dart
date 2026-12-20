// The song-preset generator against a fake Claude API, the chain rules, and the device library.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:pocket_amp/client/amp_client.dart';
import 'package:pocket_amp/cloud/claude_generator.dart';
import 'package:pocket_amp/cloud/library.dart';
import 'package:pocket_amp/cloud/preset_json.dart';
import 'package:pocket_amp/cloud/preset_rules.dart';
import 'package:pocket_amp/transport/simulated_amp.dart';
import 'package:shared_preferences/shared_preferences.dart';

const good = {
  'song': 'Sultans of Swing',
  'artist': 'Dire Straits',
  'name': 'Sultans of Swing',
  'tempo_bpm': 148,
  'level_db': 0,
  'slots': [
    {'block': 'dyn.comp', 'enabled': true, 'params': [{'key': 'sustain', 'value': 3}]},
    {'block': 'amp.ranchero57', 'enabled': true, 'params': [{'key': 'volume', 'value': 4.5}, {'key': 'tone', 'value': 7}]},
    {'block': 'cab.ir', 'enabled': true, 'params': [{'key': 'cab', 'value': 3}]},
    {'block': 'rev.plate', 'enabled': false, 'params': [{'key': 'mix', 'value': 15}]},
  ],
  'notes': 'Strat into a clean Fender-style combo.',
  'tips': 'Neck and middle pickups together, fingerpicked.',
};

Map<String, dynamic> toolCall(Map<String, dynamic> input, [String id = 'toolu_1']) =>
    {'type': 'tool_use', 'id': id, 'name': 'submit_preset', 'input': input};

Map<String, dynamic> message(List<Map<String, dynamic>> content, {String stop = 'tool_use'}) => {
      'id': 'msg_1',
      'type': 'message',
      'role': 'assistant',
      'model': 'claude-opus-5-5',
      'content': content,
      'stop_reason': stop,
      'usage': {'input_tokens': 100, 'output_tokens': 50, 'cache_read_input_tokens': 10, 'server_tool_use': {'web_search_requests': 1}},
    };

/// A fake Messages API: answers with the queued responses in order and records the requests.
class FakeApi {
  FakeApi(this.responses);
  final List<Object> responses; // a message map, or an http.Response for errors
  final requests = <http.Request>[];
  late final client = MockClient((req) async {
    requests.add(req);
    final r = responses.removeAt(0);
    return r is http.Response ? r : http.Response(jsonEncode(r), 200, headers: {'content-type': 'application/json'});
  });
  Map<String, dynamic> body(int i) => jsonDecode(requests[i].body) as Map<String, dynamic>;
}

void main() {
  late AmpClient c;

  setUp(() async {
    final sim = SimulatedAmp(File('assets/firmware_catalog.json').readAsStringSync())..latency = Duration.zero;
    c = AmpClient();
    await c.connect(sim);
    expect(c.state, LinkState.ready, reason: c.error);
  });

  ClaudeGenerator gen(FakeApi api, {String model = defaultClaudeModel}) =>
      ClaudeGenerator(apiKey: 'test-key', catalog: c.catalog, model: model, client: api.client);

  group('rules', () {
    test('the prompt lists the blocks that work without a file', () {
      final text = describeCatalog(c.catalog);
      expect(text, contains('`amp.ranchero57`'));
      expect(text, isNot(contains('amp.capture')));
      expect(text, contains('choice: 0='));
    });

    test('normalize fills defaults, clamps and reports chain limits', () {
      final r = normalizePreset({
        'name': 'A very long preset name that does not fit',
        'tempo_bpm': 999,
        'slots': [
          {'block': 'amp.ranchero57', 'params': {'volume': 99}},
          {'block': 'amp.velvet', 'params': <String, dynamic>{}},
          {'block': 'nope.block'},
        ],
      }, c.catalog, strict: true);
      expect((r.preset['name'] as String).length, nameMax);
      expect(r.preset['tempo_bpm'], 300);
      final amp = c.catalog.firstWhere((b) => b.key == 'amp.ranchero57');
      final params = (r.preset['slots'] as List)[0]['params'] as Map;
      expect(params['volume'], amp.params.firstWhere((p) => p.key == 'volume').max);
      expect(params.length, amp.params.length, reason: 'every parameter filled in');
      expect(r.errors.join(' '), allOf(contains('unknown block'), contains('more than one amp')));
      expect(normalizePreset({'slots': [{'block': 'nope.block'}]}, c.catalog, strict: false).errors, isEmpty);
    });

    test('the generated preset loads onto the amp', () {
      final r = normalizePreset(good, c.catalog, strict: true);
      expect(r.errors, isEmpty);
      final conv = presetFromJson(r.preset, c);
      expect(conv.skipped, isEmpty);
      expect(conv.preset.slots.where((s) => !s.isEmpty).length, 4);
      expect(presetCpu(r.preset, c.catalog), greaterThan(0));
    });
  });

  group('generator', () {
    test('happy path: request shape, result and sources', () async {
      final api = FakeApi([
        message([
          {'type': 'thinking', 'thinking': '', 'signature': 'sig'},
          {'type': 'server_tool_use', 'id': 'srv_1', 'name': 'web_search', 'input': {'query': 'sultans of swing gear'}},
          {
            'type': 'web_search_tool_result',
            'tool_use_id': 'srv_1',
            'content': [
              {'type': 'web_search_result', 'url': 'https://example.com/rig', 'title': 'Rig rundown', 'encrypted_content': 'x'},
            ],
          },
          toolCall(good),
        ]),
      ]);
      final r = await gen(api).generate(const GenerationRequest(song: 'sultans', guitar: 'Strat'));
      expect(r.preset['name'], 'Sultans of Swing');
      expect(r.artist, 'Dire Straits');
      expect(r.sources.single.url, 'https://example.com/rig');
      expect(r.usage['web_searches'], 1);

      final req = api.requests.single;
      expect(req.url.toString(), anthropicApiUrl);
      expect(req.headers['x-api-key'], 'test-key');
      expect(req.headers['anthropic-version'], anthropicVersion);
      expect(req.headers['anthropic-beta'], 'server-side-fallback-2026-07-01');
      final body = api.body(0);
      expect(body['model'], 'claude-opus-5-5');
      expect(body['fallbacks'], 'default');
      expect(body['output_config'], {'effort': 'medium'});
      expect(body.containsKey('tool_choice'), isFalse, reason: 'forced tool choice is refused by Opus 5.5');
      expect(body.containsKey('temperature'), isFalse);
      expect((body['system'] as List).single['cache_control'], {'type': 'ephemeral'});
      expect([for (final t in body['tools'] as List) t['name']], ['web_search', 'submit_preset']);
      expect((body['messages'] as List).single['content'], contains('My guitar: Strat'));
    });

    test('a refused chain goes back to Claude as an error tool result', () async {
      final bad = {
        ...good,
        'slots': [
          ...(good['slots'] as List),
          {'block': 'amp.velvet', 'enabled': true, 'params': <Map>[]},
        ],
      };
      final api = FakeApi([message([toolCall(bad, 't1')]), message([toolCall(good, 't2')])]);
      final r = await gen(api).generate(const GenerationRequest(song: 'sultans'));
      expect(r.preset['name'], 'Sultans of Swing');
      final second = api.body(1)['messages'] as List;
      expect(second[1], {'role': 'assistant', 'content': [toolCall(bad, 't1')]}, reason: 'assistant turn sent back unchanged');
      final result = (second[2]['content'] as List).single as Map;
      expect(result['type'], 'tool_result');
      expect(result['tool_use_id'], 't1');
      expect(result['is_error'], isTrue);
      expect(result['content'], contains('more than one amp'));
    });

    test('pause_turn continues, a text answer gets a reminder', () async {
      final api = FakeApi([
        message([{'type': 'text', 'text': 'Searching…'}], stop: 'pause_turn'),
        message([{'type': 'text', 'text': 'Here is my idea.'}], stop: 'end_turn'),
        message([toolCall(good)]),
      ]);
      await gen(api).generate(const GenerationRequest(song: 'sultans'));
      expect(api.requests.length, 3);
      final third = api.body(2)['messages'] as List;
      expect(third.last, {'role': 'user', 'content': 'Please call submit_preset with the preset now.'});
    });

    test('refusals and API errors become readable messages', () async {
      Future<String> fail(Object response) async {
        try {
          await gen(FakeApi([response])).generate(const GenerationRequest(song: 'x'));
          return 'no error';
        } on GenerationError catch (e) {
          return e.message;
        }
      }

      http.Response err(int status, String msg) =>
          http.Response(jsonEncode({'type': 'error', 'error': {'type': 'x', 'message': msg}}), status);
      expect(await fail(message([], stop: 'refusal')), contains('declined'));
      expect(await fail(err(401, 'invalid x-api-key')), contains('API key is invalid'));
      expect(await fail(err(400, 'Your credit balance is too low to access the Anthropic API.')), contains('no API credits'));
      expect(await fail(err(401, 'CORS requests are not allowed for this Organization')), contains('blocks calls from a browser'));
      expect(await fail(err(529, 'Overloaded')), contains('overloaded'));
    });

    test('Haiku gets no fallback, and web search can be turned off', () async {
      final api = FakeApi([message([toolCall(good)])]);
      await ClaudeGenerator(apiKey: 'k', catalog: c.catalog, model: 'claude-haiku-5-5', webSearch: false, client: api.client)
          .generate(const GenerationRequest(song: 'x'));
      expect(api.requests.single.headers.containsKey('anthropic-beta'), isFalse);
      expect(api.body(0).containsKey('fallbacks'), isFalse);
      expect([for (final t in api.body(0)['tools'] as List) t['name']], ['submit_preset']);
    });
  });

  test('device library: add, search, favorite, rename, delete', () async {
    SharedPreferences.setMockInitialValues({});
    final lib = DeviceLibrary.instance;
    final preset = normalizePreset(good, c.catalog, strict: true).preset;
    final a = await lib.add(NewEntry(preset: preset, name: 'Sultans of Swing', song: 'Sultans of Swing', artist: 'Dire Straits', origin: 'ai',
        model: 'claude-opus-5-5', sources: const [(title: 'Rig', url: 'https://example.com')]));
    final b = await lib.add(NewEntry(preset: preset, name: 'My tone'));
    expect(b.id, a.id + 1);
    expect((await lib.list()).map((e) => e.name), ['My tone', 'Sultans of Swing']);
    expect((await lib.list(query: 'dire')).single.id, a.id);
    expect((await lib.list(query: 'fender-style')), isEmpty, reason: 'no notes given yet');
    final n = await lib.add(NewEntry(preset: preset, name: 'Notes test', notes: 'Strat into a Fender-style combo.'));
    expect((await lib.list(query: 'fender-STYLE')).single.id, n.id);
    expect((await lib.list(query: 'ranchero', catalog: c.catalog)).length, 3, reason: 'every entry uses the Ranchero 57');
    expect(await lib.list(query: 'velvet', catalog: c.catalog), isEmpty);
    expect(await lib.list(query: 'ranchero'), isEmpty, reason: 'block names come from the catalog');
    await lib.delete(n.id);
    expect(a.sources.single.url, 'https://example.com');
    expect(a.generated, isTrue);
    await lib.update(a.id, {'favorite': true, 'name': 'Sultans'});
    expect((await lib.list(favorites: true)).single.name, 'Sultans');
    await lib.delete(a.id);
    expect((await lib.list()).map((e) => e.id), [b.id]);
  });
}
