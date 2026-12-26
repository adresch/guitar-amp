import 'package:flutter/material.dart';

import '../../client/auto_connect.dart';
import '../../protocol/protocol.dart';
import '../common.dart';
import '../firmware_update.dart';

class DeviceScreen extends StatefulWidget {
  const DeviceScreen({super.key, required this.onDisconnect});
  final VoidCallback onDisconnect;
  @override
  State<DeviceScreen> createState() => _DeviceScreenState();
}

class _DeviceScreenState extends State<DeviceScreen> {
  late final client = AmpScope.of(context);

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    client.setMeters(true);
  }

  @override
  void dispose() {
    client.setMeters(false);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final st = c.status;
    String v(List<int> f) => f.join('.');
    Widget meter(String label, int db) => Row(children: [
          SizedBox(width: 62, child: Text(label, style: const TextStyle(color: Palette.muted, fontSize: 12))),
          Expanded(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(3),
              child: LinearProgressIndicator(
                value: ((db + 60) / 60).clamp(0.0, 1.0),
                minHeight: 6,
                backgroundColor: Palette.cardHi,
                color: db > -3 ? Colors.redAccent : c.accent,
              ),
            ),
          ),
          SizedBox(width: 56, child: Text(db <= -120 ? '–' : '$db dB', textAlign: TextAlign.right, style: const TextStyle(fontSize: 12))),
        ]);
    Widget tile(IconData icon, String title, String sub, {bool on = false}) => Expanded(
          child: Container(
            padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 6),
            decoration: BoxDecoration(
              color: on ? c.accent.withValues(alpha: 0.14) : Palette.card,
              borderRadius: BorderRadius.circular(14),
              border: on ? Border.all(color: c.accent, width: 1.5) : null,
            ),
            child: Column(children: [
              Icon(icon, color: on ? c.accent : Palette.muted),
              const SizedBox(height: 6),
              Text(title, style: const TextStyle(fontSize: 12)),
              Text(sub, style: TextStyle(fontSize: 11, color: on ? c.accent : Palette.faint)),
            ]),
          ),
        );

    return ListView(padding: const EdgeInsets.fromLTRB(16, 12, 16, 24), children: [
      Row(children: [
        const Text('Device', style: TextStyle(fontSize: 30, fontWeight: FontWeight.w600)),
        const Spacer(),
        Flexible(child: Text(c.ampName, style: const TextStyle(color: Palette.muted, fontSize: 12), overflow: TextOverflow.ellipsis)),
      ]),
      const SizedBox(height: 14),
      Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(color: Palette.card, borderRadius: BorderRadius.circular(18)),
        child: Column(children: [
          Row(children: [
            Icon(st.hasBattery ? Icons.battery_5_bar : Icons.usb, color: c.accent, size: 30),
            const SizedBox(width: 12),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(st.hasBattery ? '${st.batteryPct}% · about ${(st.minutesLeft / 60).toStringAsFixed(1)} h left' : 'USB powered',
                    style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
                Text('DSP load ${st.cpuPct}%', style: const TextStyle(color: Palette.muted, fontSize: 12)),
              ]),
            ),
          ]),
          const SizedBox(height: 14),
          meter('Input', c.meterIn),
          const SizedBox(height: 8),
          meter('Output', c.meterOut),
        ]),
      ),
      const SizedBox(height: 18),
      const Text('OUTPUTS', style: TextStyle(color: Palette.faint, fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.w700)),
      const SizedBox(height: 10),
      Row(children: [
        tile(Icons.headphones, 'Headphones', st.hpPlugged ? 'Plugged in' : 'Unplugged', on: st.hpPlugged),
        const SizedBox(width: 8),
        tile(Icons.bluetooth_audio, 'Bluetooth audio', st.a2dp == 2 ? 'Streaming' : (st.a2dp == 1 ? 'Connected' : 'Not yet'), on: st.a2dp > 0),
        const SizedBox(width: 8),
        tile(Icons.usb, 'USB audio', st.usbAudio ? 'Active' : 'Off', on: st.usbAudio),
      ]),
      const SizedBox(height: 18),
      const Text('SOUND', style: TextStyle(color: Palette.faint, fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.w700)),
      const SizedBox(height: 6),
      ListTile(
        title: const Text('Input gain'),
        subtitle: const Text('×2 for low-output single coils'),
        trailing: SegmentedButton<double>(
          segments: const [ButtonSegment(value: 0, label: Text('×1')), ButtonSegment(value: 1, label: Text('×2'))],
          selected: {c.globals[GlobalKeys.inputGain] ?? 0},
          onSelectionChanged: (s) => runAction(context, () => c.setGlobal(GlobalKeys.inputGain, s.first)),
        ),
      ),
      _GlobalSlider(keyId: GlobalKeys.btLevel, label: 'Bluetooth music level', min: -40, max: 0, unit: 'dB'),
      _GlobalSlider(keyId: GlobalKeys.led, label: 'LED brightness', min: 0, max: 100, unit: '%'),
      const SizedBox(height: 18),
      const Text('ABOUT', style: TextStyle(color: Palette.faint, fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.w700)),
      ListTile(
        title: const Text('Amp firmware'),
        subtitle: const Text('Update from pocket_amp.bin, or pocket_amp_esp32.bin for Bluetooth'),
        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
          Text(v(c.fwDaisy)),
          const SizedBox(width: 8),
          OutlinedButton(onPressed: () => pickAndUpdateFirmware(context, c), child: const Text('Update…')),
        ]),
      ),
      ListTile(title: const Text('Bluetooth firmware'), trailing: Text(c.fwEsp.every((x) => x == 0) ? 'Unknown' : v(c.fwEsp))),
      if (AutoConnect.instance.supported)
        SwitchListTile(
          activeThumbColor: c.accent,
          title: const Text('Connect automatically'),
          subtitle: Text('To ${AutoConnect.instance.lastName ?? 'the last amp used over Bluetooth'} when the app opens. Disconnect stops it until you connect again.',
              style: const TextStyle(color: Palette.muted, fontSize: 12)),
          value: AutoConnect.instance.enabled,
          onChanged: (on) async {
            await AutoConnect.instance.setEnabled(on);
            if (mounted) setState(() {});
          },
        ),
      const SizedBox(height: 8),
      OutlinedButton(onPressed: widget.onDisconnect, style: OutlinedButton.styleFrom(minimumSize: const Size(0, 48)), child: const Text('Disconnect')),
    ]);
  }
}

class _GlobalSlider extends StatefulWidget {
  const _GlobalSlider({required this.keyId, required this.label, required this.min, required this.max, required this.unit});
  final int keyId;
  final String label, unit;
  final double min, max;
  @override
  State<_GlobalSlider> createState() => _GlobalSliderState();
}

class _GlobalSliderState extends State<_GlobalSlider> {
  double? dragging;
  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final v = dragging ?? (c.globals[widget.keyId] ?? widget.min);
    return ListTile(
      title: Text(widget.label),
      trailing: Text('${v.round()} ${widget.unit}'),
      subtitle: Slider(
        value: v.clamp(widget.min, widget.max),
        min: widget.min,
        max: widget.max,
        activeColor: c.accent,
        onChanged: (x) => setState(() => dragging = x),
        onChangeEnd: (x) async {
          await runAction(context, () => c.setGlobal(widget.keyId, x.roundToDouble()));
          if (mounted) setState(() => dragging = null);
        },
      ),
    );
  }
}
