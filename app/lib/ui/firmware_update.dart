import 'dart:async';
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../client/amp_client.dart';
import '../protocol/protocol.dart';

/// "Update firmware": the user picks the Daisy image (pocket_amp.bin) or the Bluetooth (ESP32)
/// image (pocket_amp_esp32.bin), the app sends it, the chip checks and installs it, restarts, and
/// the app connects again. The amp keeps its current firmware if anything goes wrong before the
/// install.
Future<void> pickAndUpdateFirmware(BuildContext context, AmpClient c) async {
  // The app swaps to the connect screen while the amp restarts, so hold on to the navigator and
  // messenger rather than this screen's context.
  final nav = Navigator.of(context, rootNavigator: true);
  final messenger = ScaffoldMessenger.of(context);
  void say(String s) => messenger
    ..clearSnackBars()
    ..showSnackBar(SnackBar(content: Text(s), behavior: SnackBarBehavior.floating));

  final file = await FilePicker.pickFile(type: FileType.custom, allowedExtensions: ['bin']);
  if (file == null || !context.mounted) return;
  final bytes = await file.readAsBytes();
  if (!context.mounted) return;
  switch (firmwareTarget(bytes)) {
    case FirmwareTarget.esp32:
      if (!context.mounted) return;
      return _updateEsp(context, c, file.name, bytes, nav, say);
    case null:
      say('"${file.name}" is not an amp or Bluetooth firmware file.');
      return;
    case FirmwareTarget.daisy:
      break;
  }
  final from = c.fwDaisy.join('.');
  final go = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('Update amp firmware?'),
      content: Text('"${file.name}" (${(bytes.length / 1024).round()} KB) replaces firmware $from. '
          'Sound stops while it installs and the amp restarts, about 15 seconds. '
          'Keep the amp powered and nearby.'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
        FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Update')),
      ],
    ),
  );
  if (go != true || !context.mounted) return;

  final stage = ValueNotifier<String>('Sending');
  final progress = ValueNotifier<double>(0);
  showDialog<void>(
    context: context,
    barrierDismissible: false,
    builder: (_) => PopScope(
      canPop: false,
      child: AlertDialog(
        title: const Text('Updating the amp'),
        content: ValueListenableBuilder<String>(
          valueListenable: stage,
          builder: (_, s, __) => Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(const {
                  'Sending': 'Sending the new firmware…',
                  'Checking': 'The amp is checking it…',
                  'Installing': 'Installing. Keep the amp powered…',
                  'Restarting': 'The amp is restarting…',
                }[s] ??
                s),
            const SizedBox(height: 12),
            ValueListenableBuilder<double>(
              valueListenable: progress,
              builder: (_, v, __) => LinearProgressIndicator(value: s == 'Sending' && v > 0 ? v : null),
            ),
          ]),
        ),
      ),
    ),
  );
  try {
    await c.updateFirmware(bytes, onStage: (s) => stage.value = s, onProgress: (v) => progress.value = v);
    say('Amp firmware updated: $from → ${c.fwDaisy.join('.')}');
  } on AmpError catch (e) {
    say(e.status == Status.unknownType
        ? 'This amp firmware ($from) cannot update itself. Flash it once over USB (see the firmware docs), '
            'then the app can update it.'
        : e.status == Status.crcMismatch
            ? 'The file arrived damaged, so the amp kept its firmware. Try again.'
            : 'Update failed: $e. The amp keeps its current firmware.');
  } catch (e) {
    say(e.toString().replaceFirst('Bad state: ', ''));
  } finally {
    nav.pop();
    stage.dispose();
    progress.dispose();
  }
}

Future<void> _updateEsp(BuildContext context, AmpClient c, String name, Uint8List bytes, NavigatorState nav,
    void Function(String) say) async {
  final from = c.fwEsp.every((x) => x == 0) ? 'the current one' : c.fwEsp.join('.');
  final go = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('Update Bluetooth firmware?'),
      content: Text('"$name" (${(bytes.length / 1024).round()} KB) replaces Bluetooth firmware $from. '
          'It takes about a minute${c.ampName.contains('USB') ? '' : ' over Bluetooth'}, then the Bluetooth chip '
          'restarts and Bluetooth music stops for a few seconds. Keep the amp powered and nearby. '
          'If the new firmware does not start, the amp goes back to the old one on its own.'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
        FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Update')),
      ],
    ),
  );
  if (go != true || !context.mounted) return;

  final stage = ValueNotifier<String>('Preparing');
  final progress = ValueNotifier<double>(0);
  showDialog<void>(
    context: context,
    barrierDismissible: false,
    builder: (_) => PopScope(
      canPop: false,
      child: AlertDialog(
        title: const Text('Updating Bluetooth'),
        content: ValueListenableBuilder<String>(
          valueListenable: stage,
          builder: (_, s, __) => Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(const {
                  'Preparing': 'Making room for the new firmware…',
                  'Sending': 'Sending the new firmware…',
                  'Checking': 'The Bluetooth chip is checking it…',
                  'Restarting': 'The Bluetooth chip is restarting…',
                }[s] ??
                s),
            const SizedBox(height: 12),
            ValueListenableBuilder<double>(
              valueListenable: progress,
              builder: (_, v, __) => LinearProgressIndicator(value: s == 'Sending' && v > 0 ? v : null),
            ),
          ]),
        ),
      ),
    ),
  );
  try {
    await c.updateEspFirmware(bytes, onStage: (s) => stage.value = s, onProgress: (v) => progress.value = v);
    final now = c.fwEsp.every((x) => x == 0) ? '' : ': now ${c.fwEsp.join('.')}';
    say('Bluetooth firmware updated$now');
  } on AmpError catch (e) {
    say(e.status == Status.unknownType
        ? 'This amp cannot pass a Bluetooth update through. Update the amp firmware first, then try again.'
        : e.status == Status.crcMismatch
            ? 'The file arrived damaged, so the Bluetooth chip kept its firmware. Try again.'
            : 'Update failed: $e. The Bluetooth chip keeps its current firmware.');
  } on TimeoutException {
    say('The Bluetooth chip stopped answering, so it keeps its current firmware. Try again.');
  } catch (e) {
    say(e.toString().replaceFirst('Bad state: ', ''));
  } finally {
    nav.pop();
    stage.dispose();
    progress.dispose();
  }
}
