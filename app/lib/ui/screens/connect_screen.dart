import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../client/amp_client.dart';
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

  @override
  void dispose() {
    _sub?.cancel();
    BleTransport.stopScan().catchError((Object _) {});
    super.dispose();
  }

  Future<void> _scan() async {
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

  Future<void> _open(AmpTransport t) async {
    await BleTransport.stopScan().catchError((Object _) {});
    if (!mounted) return;
    await AmpScope.of(context).connect(t);
  }

  /// The browser's port picker must open straight from the tap, before anything else is awaited.
  Future<void> _usb() async {
    final t = await UsbTransport.pick();
    if (t != null) await _open(t);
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
            const SizedBox(height: 8),
            FilledButton.icon(
              style: FilledButton.styleFrom(backgroundColor: accent, foregroundColor: Colors.black, minimumSize: const Size(0, 52)),
              onPressed: busy || scanning ? null : _scan,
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
