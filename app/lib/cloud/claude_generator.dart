// Turns a song into a preset with Claude, called straight from the app with the user's own API key.
//
// Claude may research the song's guitar tone with web search (run by Anthropic, nothing to host),
// then must finish by calling the `submit_preset` tool (strict schema). The app checks the chain
// against the amp's limits and, if something is wrong, sends the problems back as the tool result
// so Claude can fix them.
//
// A tool is used for the answer instead of JSON output mode (`output_config.format`) because web
// search results carry citations, which JSON output mode doesn't accept.
//
// There is no official Anthropic SDK for Dart, so this is the Messages API over plain HTTPS.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../protocol/protocol.dart';
import 'preset_rules.dart';

const anthropicApiUrl = 'https://api.anthropic.com/v1/messages';
const anthropicVersion = '2026-10-21';

/// Models offered in the app, best first.
const claudeModels = [
  (id: 'claude-opus-5-5', name: 'Claude Opus 5.5', note: 'Best results'),
  (id: 'claude-sonnet-5-5', name: 'Claude Sonnet 5.5', note: 'Faster, about half the price'),
  (id: 'claude-haiku-5-5', name: 'Claude Haiku 5.5', note: 'Fastest and cheapest'),
];
const defaultClaudeModel = 'claude-opus-5-5';

/// Models that accept the server-side refusal fallback (`fallbacks: "default"`): if Claude declines,
/// the API retries the request on another model instead of returning the refusal.
const _fallbackModels = {'claude-opus-5-5', 'claude-opus-5', 'claude-fable-5-2', 'claude-fable-5-1', 'claude-sonnet-5-5'};
const _fallbackBeta = 'server-side-fallback-2026-07-01';
const _maxRounds = 8; // model calls per generation: searches resumed, fixes after a refused chain, reminders

class GenerationError implements Exception {
  final String message;
  GenerationError(this.message);
  @override
  String toString() => message;
}

class GenerationRequest {
  final String song, artist, guitar, notes;
  const GenerationRequest({required this.song, this.artist = '', this.guitar = '', this.notes = ''});
}

class GeneratedPreset {
  final Map<String, dynamic> preset; // normalized key-based preset
  final String song, artist, notes, tips, model;
  final List<({String title, String url})> sources;
  final Map<String, int> usage;
  GeneratedPreset(this.preset, this.song, this.artist, this.notes, this.tips, this.sources, this.model, this.usage);
}

class ClaudeGenerator {
  ClaudeGenerator({
    required this.apiKey,
    required List<BlockDesc> catalog,
    this.model = defaultClaudeModel,
    this.effort = 'medium',
    this.webSearch = true,
    http.Client? client,
  })  : catalog = List.unmodifiable(catalog),
        _client = client ?? http.Client();

  final String apiKey, model, effort;
  final bool webSearch;
  final List<BlockDesc> catalog;
  final http.Client _client;

  bool get _fallbacks => _fallbackModels.contains(model);

  String get systemPrompt => '''You design presets for Pocket amp, a small digital guitar amp, so that a player can get close to the guitar tone of a given song.

The amp runs a chain of up to $slotCount blocks, processed in order. Rules:
- At most one amp block and at most one cab block.
- The sum of the blocks' cpu costs must stay at or below $cpuBudget, counting bypassed blocks.
- Use only the blocks and parameter keys listed below, with values in the listed ranges. Choice parameters take the number of the choice.
- A typical order is: dynamics, drive, amp, cab, EQ, modulation, delay, reverb, utility. The exception is the wah: put it before the drives and the amp, as on a real pedalboard. There is no expression pedal: use the wah's Auto mode for a picking-controlled wah and Fixed for a parked (cocked) wah.
- Parameters you leave out get their default value, but set every parameter that matters for the tone.
- Add blocks that the song needs only in some parts (a boost for the solo, a delay for the bridge) bypassed (enabled false) and say so in the tips.
- tempo_bpm is the song's tempo; tempo-synced delays and tremolos follow it.
- level_db trims the preset's output (-20 to +6 dB); keep it near 0 unless the chain is much louder or quieter than a clean preset.

How to work:
- Think about which guitar, amp, pedals and settings were used on the recording. If you're not sure, search the web; prefer interviews, rig rundowns and gear sites over forum guesses.
- Map that gear onto the closest blocks here. The amps are models of classic circuits; pick by character (tweed/small combo breakup, blackface sparkling clean, class-A chime, British plexi crunch, 80s British crunch, dumble-style overdrive, Californian smooth lead, modern high gain, all-tube bass head), not by name. For a bass part, use the bass amp with a bass cab (8x10 or 1x15) and open the cab's low cut to about 30 Hz.
- Finish by calling `submit_preset` exactly once with the preset. Name it after the song (at most $nameMax characters).
- In `notes` (2 to 4 sentences) explain the main choices and which original gear they stand in for. In `tips`, say what to do on the guitar: pickup position, volume and tone knobs, picking, and which bypassed blocks to switch on when.
- If the song has no electric guitar, or you can't identify it, still submit your best guess for its style and say so in the notes.

# Blocks
${describeCatalog(catalog)}
''';

  List<Map<String, dynamic>> get tools {
    final blocks = generatable(catalog);
    final blockKeys = [for (final b in blocks) b.key]..sort();
    final paramKeys = {for (final b in blocks) for (final p in b.params) if (p.unit != Units.file) p.key}.toList()..sort();
    return [
      if (webSearch) {'type': 'web_search_20260318', 'name': 'web_search', 'max_uses': 4},
      {
        'name': 'submit_preset',
        'description': 'Submit the finished preset. The app checks it against the amp\'s limits; '
            'if it\'s refused, the result lists the problems to fix, and you call this tool again.',
        'strict': true,
        'input_schema': {
          'type': 'object',
          'properties': {
            'song': {'type': 'string', 'description': 'Song title, as identified'},
            'artist': {'type': 'string', 'description': 'Artist, as identified'},
            'name': {'type': 'string', 'description': 'Preset name, at most $nameMax characters'},
            'tempo_bpm': {'type': 'number'},
            'level_db': {'type': 'number'},
            'slots': {
              'type': 'array',
              'description': 'The chain in signal order, at most $slotCount blocks',
              'items': {
                'type': 'object',
                'properties': {
                  'block': {'type': 'string', 'enum': blockKeys},
                  'enabled': {'type': 'boolean'},
                  'params': {
                    'type': 'array',
                    'items': {
                      'type': 'object',
                      'properties': {
                        'key': {'type': 'string', 'enum': paramKeys},
                        'value': {'type': 'number'},
                      },
                      'required': ['key', 'value'],
                      'additionalProperties': false,
                    },
                  },
                },
                'required': ['block', 'enabled', 'params'],
                'additionalProperties': false,
              },
            },
            'notes': {'type': 'string'},
            'tips': {'type': 'string'},
          },
          'required': ['song', 'artist', 'name', 'tempo_bpm', 'level_db', 'slots', 'notes', 'tips'],
          'additionalProperties': false,
        },
      },
    ];
  }

  Future<GeneratedPreset> generate(GenerationRequest req) async {
    var ask = 'Song: ${req.song.trim()}';
    if (req.artist.trim().isNotEmpty) ask += '\nArtist: ${req.artist.trim()}';
    if (req.guitar.trim().isNotEmpty) ask += '\nMy guitar: ${req.guitar.trim()}';
    if (req.notes.trim().isNotEmpty) ask += '\nWhat I want: ${req.notes.trim()}';
    final messages = <Map<String, dynamic>>[
      {'role': 'user', 'content': ask},
    ];
    final system = systemPrompt;
    final toolList = tools;
    final sources = <String, String>{};
    final usage = {'input_tokens': 0, 'output_tokens': 0, 'cache_read_input_tokens': 0, 'web_searches': 0};

    for (var round = 0; round < _maxRounds; round++) {
      final r = await _call(system, toolList, messages);
      _addUsage(usage, r['usage']);
      final content = (r['content'] as List? ?? const []).whereType<Map>().map((b) => b.cast<String, dynamic>()).toList();
      _collectSources(content, sources);
      // The whole content goes back unchanged (thinking blocks included), as the API expects.
      messages.add({'role': 'assistant', 'content': content});

      final stop = r['stop_reason'];
      if (stop == 'refusal') throw GenerationError('Claude declined to make this preset.');
      if (stop == 'pause_turn') continue; // a long web search turn: let the API continue it
      if (stop == 'max_tokens') throw GenerationError('Claude\'s answer was cut off; try again.');

      final call = content.where((b) => b['type'] == 'tool_use' && b['name'] == 'submit_preset').firstOrNull;
      if (call == null) {
        messages.add({'role': 'user', 'content': 'Please call submit_preset with the preset now.'});
        continue;
      }
      final data = (call['input'] as Map?)?.cast<String, dynamic>() ?? const <String, dynamic>{};
      final checked = normalizePreset(data, catalog, strict: true);
      final errors = [...checked.errors, if ((checked.preset['slots'] as List).isEmpty) 'The chain is empty.'];
      if (errors.isNotEmpty) {
        messages.add({
          'role': 'user',
          'content': [
            {
              'type': 'tool_result',
              'tool_use_id': call['id'],
              'is_error': true,
              'content': 'The amp can\'t run this preset:\n- ${errors.join('\n- ')}\nFix it and call submit_preset again.',
            },
          ],
        });
        continue;
      }
      String text(String k, String d) => '${data[k] ?? ''}'.trim().isEmpty ? d : '${data[k]}'.trim();
      return GeneratedPreset(
        checked.preset,
        text('song', req.song.trim()),
        text('artist', req.artist.trim()),
        text('notes', ''),
        text('tips', ''),
        [for (final e in sources.entries) (title: e.value, url: e.key)],
        '${r['model'] ?? model}',
        usage,
      );
    }
    throw GenerationError('Claude didn\'t produce a valid preset; try again or add details.');
  }

  Future<Map<String, dynamic>> _call(String system, List<Map<String, dynamic>> toolList, List<Map<String, dynamic>> messages) async {
    final body = <String, dynamic>{
      'model': model,
      'max_tokens': 16000,
      // The system prompt (rules + catalog) is the same for every song: cache it.
      'system': [
        {'type': 'text', 'text': system, 'cache_control': {'type': 'ephemeral'}},
      ],
      'tools': toolList,
      'messages': messages,
      if (effort.isNotEmpty) 'output_config': {'effort': effort},
      if (_fallbacks) 'fallbacks': 'default',
    };
    final headers = {
      'content-type': 'application/json',
      'x-api-key': apiKey,
      'anthropic-version': anthropicVersion,
      if (_fallbacks) 'anthropic-beta': _fallbackBeta,
      // The browser app calls the API itself with the user's own key (no server in between).
      if (kIsWeb) 'anthropic-dangerous-direct-browser-access': 'true',
    };
    final http.Response res;
    try {
      res = await _client.post(Uri.parse(anthropicApiUrl), headers: headers, body: jsonEncode(body)).timeout(const Duration(minutes: 10));
    } on TimeoutException {
      throw GenerationError('Claude took too long to answer; try again.');
    } catch (e) {
      throw GenerationError('Can\'t reach the Claude API. Check the internet connection.');
    }
    Map<String, dynamic> json;
    try {
      json = (jsonDecode(utf8.decode(res.bodyBytes)) as Map).cast<String, dynamic>();
    } catch (_) {
      throw GenerationError('Claude API error ${res.statusCode}; try again.');
    }
    if (res.statusCode == 200) return json;
    throw GenerationError(_describeError(res.statusCode, json));
  }

  String _describeError(int status, Map<String, dynamic> json) {
    final err = (json['error'] as Map?) ?? const {};
    final msg = '${err['message'] ?? ''}';
    final lower = msg.toLowerCase();
    if (lower.contains('cors requests are not allowed')) {
      return 'Your Anthropic organization blocks calls from a browser. Use the phone or desktop app instead.';
    }
    if (lower.contains('credit balance')) {
      return 'Your Anthropic account has no API credits left. Add credits under Billing in the Claude Console.';
    }
    return switch (status) {
      401 => 'The Claude API key is invalid. Check it in the Songs settings.',
      403 => 'This API key can\'t use $model${msg.isEmpty ? '' : ': $msg'}',
      404 => 'Unknown model $model.',
      413 => 'The request is too large.',
      429 => 'Rate limited by the Claude API; try again in a minute.',
      529 => 'The Claude API is overloaded right now; try again in a minute.',
      >= 500 => 'Claude API error $status; try again.',
      _ => 'The Claude API refused the request${msg.isEmpty ? '' : ': $msg'}',
    };
  }

  void close() => _client.close();
}

void _addUsage(Map<String, int> total, Object? u) {
  if (u is! Map) return;
  int n(Object? v) => v is num ? v.toInt() : 0;
  total['input_tokens'] = total['input_tokens']! + n(u['input_tokens']) + n(u['cache_creation_input_tokens']);
  total['output_tokens'] = total['output_tokens']! + n(u['output_tokens']);
  total['cache_read_input_tokens'] = total['cache_read_input_tokens']! + n(u['cache_read_input_tokens']);
  final stu = u['server_tool_use'];
  if (stu is Map) total['web_searches'] = total['web_searches']! + n(stu['web_search_requests']);
}

void _collectSources(List<Map<String, dynamic>> content, Map<String, String> sources) {
  for (final b in content) {
    if (b['type'] != 'web_search_tool_result') continue;
    final results = b['content'];
    if (results is! List) continue; // an error object, not a result list
    for (final r in results.whereType<Map>()) {
      final url = r['url'];
      if (url is String && url.isNotEmpty && !sources.containsKey(url) && sources.length < 12) {
        sources[url] = '${r['title'] ?? ''}'.isEmpty ? url : '${r['title']}';
      }
    }
  }
}

/// Checks an API key with a free call (the model list). Throws a [GenerationError] if the API
/// refuses the key; a network problem doesn't count against it.
Future<void> checkClaudeKey(String key, {http.Client? client}) async {
  final c = client ?? http.Client();
  try {
    final res = await c.get(Uri.parse('https://api.anthropic.com/v1/models?limit=1'), headers: {
      'x-api-key': key,
      'anthropic-version': anthropicVersion,
      if (kIsWeb) 'anthropic-dangerous-direct-browser-access': 'true',
    }).timeout(const Duration(seconds: 15));
    if (res.statusCode == 401) throw GenerationError('Anthropic doesn\'t accept this API key. Copy it again from the Claude Console.');
    if (res.statusCode == 403) throw GenerationError('This API key isn\'t allowed to call Claude.');
  } on GenerationError {
    rethrow;
  } catch (_) {
    // Offline or blocked: keep the key, the first generation will tell.
  } finally {
    if (client == null) c.close();
  }
}
