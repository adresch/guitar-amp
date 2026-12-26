import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../client/amp_client.dart';
import '../../client/auto_connect.dart';
import '../../transport/ble_transport.dart';
import '../../transport/simulated_amp.dart';
import '../../transport/transport.dart';
import '../../transport/usb_transport.dart';
import '../common.dart';

class ConnectScreen extends StatefulWidget {
  const ConnectScreen({super.key});
  @override
  State<ConnectScreen> createState() => _ConnectScreenState();
}

class _ConnectScreenState extends State<ConnectScreen> {
  List<AmpCandidate> found = [];
  bool scanning = false;
  String? scanError;
  StreamSubscription<List<AmpCandidate>>? _sub;
  /// Looking for the last amp on our own (see AutoConnect). Completes with it, or null.
  Completer<AmpCandidate?>? _auto;
  bool get autoSearching => _auto != null;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _autoConnect());
  }

  @override
  void dispose() {
    _endAuto();
    _sub?.cancel();
    BleTransport.stopScan().catchError((Object _) {});
    super.dispose();
  }

  /// Scans for the last amp and connects as soon as it shows up (up to 30 s: long enough to switch it on).
  Future<void> _autoConnect() async {
    final a = AutoConnect.instance;
    if (!mounted || !a.shouldTry || autoSearching || scanning) return;
    if (AmpScope.of(context).state == LinkState.connecting) return;
    final done = Completer<AmpCandidate?>();
    setState(() {
      _auto = done;
      scanError = null;
      found = [];
    });
    AmpCandidate? hit;
    try {
      await _sub?.cancel();
      _sub = BleTransport.scan(timeout: const Duration(seconds: 30)).listen((l) {
        if (mounted) setState(() => found = l);
        final m = l.where((x) => x.id == a.lastId).firstOrNull;
        if (m != null && !done.isCompleted) done.complete(m);
      }, onError: (Object e) {
        if (!done.isCompleted) done.completeError(e);
      });
      hit = await done.future.timeout(const Duration(seconds: 30), onTimeout: () => null);
    } catch (_) {
      // Bluetooth off or unavailable: stay on this screen, the buttons still work.
    }
    if (!mounted || _auto != done) return;   // cancelled, or the screen went away
    setState(() => _auto = null);
    if (hit != null) {
      await _open(hit.open(), auto: true);
    } else {
      await BleTransport.stopScan().catchError((Object _) {});
    }
  }

  void _endAuto() {
    final d = _auto;
    _auto = null;
    if (d != null && !d.isCompleted) d.complete(null);
  }

  void _cancelAuto() {
    AutoConnect.instance.pause();
    setState(_endAuto);
    BleTransport.stopScan().catchError((Object _) {});
  }

  Future<void> _scan() async {
    _endAuto();
    setState(() {
      scanning = true;
      scanError = null;
      found = [];
    });
    try {
      await _sub?.cancel();
      _sub = BleTransport.scan().listen((l) => setState(() => found = l));
      await Future<void>.delayed(const Duration(seconds: 8));
    } catch (e) {
      scanError = 'Bluetooth isn\'t available here ($e)';
    }
    if (mounted) setState(() => scanning = false);
  }

  Future<void> _open(AmpTransport t, {bool auto = false}) async {
    _endAuto();
    await BleTransport.stopScan().catchError((Object _) {});
    if (!mounted) return;
    final c = AmpScope.of(context);
    await c.connect(t);
    final a = AutoConnect.instance;
    if (c.isReady && t is BleTransport) {
      await a.remember(t.id, t.name);
    } else if (auto) {
      a.pause();   // it failed (the error shows): don't keep trying behind the user's back
    }
  }

  Future<void> _setAuto(bool on) async {
    await AutoConnect.instance.setEnabled(on);
    if (!mounted) return;
    setState(() {});
    if (on) {
      _autoConnect();
    } else if (autoSearching) {
      _cancelAuto();
    }
  }

  /// The browser's port picker must open straight from the tap, before anything else is awaited.
  Future<void> _usb() async {
    AmpTransport? t;
    try {
      t = await UsbTransport.pick();
    } on StateError catch (e) {
      if (mounted) setState(() => scanError = e.message);
      return;
    }
    if (t == null) return;
    if (mounted) setState(() => scanError = null);
    await _open(t);
  }

  Future<void> _demo() async {
    final json = await rootBundle.loadString('assets/firmware_catalog.json');
    await _open(SimulatedAmp(json));
  }

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    const accent = Color(0xFFE0A54A);
    final busy = c.state == LinkState.connecting;
    final a = AutoConnect.instance;
    return Scaffold(
      body: SafeArea(
        child: MaxWidth(
          maxWidth: 480,
          child: Padding(
            padding: const EdgeInsets.all(20),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Spacer(),
            Center(
              child: Container(
                width: 84,
                height: 84,
                decoration: const BoxDecoration(shape: BoxShape.circle, color: Color(0x33E0A54A)),
                child: const Icon(Icons.graphic_eq, size: 40, color: accent),
              ),
            ),
            const SizedBox(height: 18),
            Center(child: Text('Pocket amp', style: GoogleFonts.yellowtail(fontSize: 44, color: Palette.text))),
            const SizedBox(height: 8),
            const Text('Turn the amp on and connect over Bluetooth. A new phone pairs while pairing mode is open: hold both preset buttons for 3 seconds.',
                textAlign: TextAlign.center, style: TextStyle(color: Palette.muted)),
            if (isWide(context)) const SizedBox(height: 40) else const Spacer(),
            if (busy) ...[
              LinearProgressIndicator(value: c.connectProgress, color: accent),
              const SizedBox(height: 8),
              Text('Connecting to ${c.ampName}…', textAlign: TextAlign.center, style: const TextStyle(color: Palette.muted)),
              const SizedBox(height: 20),
            ],
            if (autoSearching && !busy) ...[
              const LinearProgressIndicator(color: accent),
              const SizedBox(height: 8),
              Text('Looking for ${a.lastName ?? 'your amp'}…', textAlign: TextAlign.center, style: const TextStyle(color: Palette.muted)),
              Center(child: TextButton(onPressed: _cancelAuto, child: const Text('Cancel'))),
              const SizedBox(height: 8),
            ],
            if (c.error != null && !busy)
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: Text(c.error!, textAlign: TextAlign.center, style: const TextStyle(color: Color(0xFFFF8A7A))),
              ),
            if (scanError != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: Text(scanError!, textAlign: TextAlign.center, style: const TextStyle(color: Palette.muted)),
              ),
            for (final a in found)
              Card(
                color: Palette.card,
                child: ListTile(
                  leading: const Icon(Icons.speaker_outlined),
                  title: Text(a.name),
                  subtitle: Text(a.rssi == null ? a.id : '${a.rssi} dBm'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: busy ? null : () => _open(a.open()),
                ),
              ),
            if (a.supported && a.lastId != null)
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                activeThumbColor: accent,
                title: const Text('Connect automatically'),
                subtitle: Text('To ${a.lastName ?? 'the last amp'} when it\'s on', style: const TextStyle(color: Palette.muted)),
                value: a.enabled,
                onChanged: busy ? null : _setAuto,
              ),
            const SizedBox(height: 8),
            FilledButton.icon(
              style: FilledButton.styleFrom(backgroundColor: accent, foregroundColor: Colors.black, minimumSize: const Size(0, 52)),
              onPressed: busy || scanning || autoSearching ? null : _scan,
              icon: scanning ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.bluetooth_searching),
              label: Text(scanning ? 'Looking for amps…' : 'Find my amp'),
            ),
            if (UsbTransport.supported) ...[
              const SizedBox(height: 10),
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(minimumSize: const Size(0, 48)),
                onPressed: busy ? null : _usb,
                icon: const Icon(Icons.usb),
                label: const Text('Connect over USB'),
              ),
            ],
            const SizedBox(height: 10),
            OutlinedButton(
              style: OutlinedButton.styleFrom(minimumSize: const Size(0, 48)),
              onPressed: busy ? null : _demo,
              child: const Text('Try the demo amp'),
            ),
            if (isWide(context)) const Spacer(),
          ]),
          ),
        ),
      ),
    );
  }
}
