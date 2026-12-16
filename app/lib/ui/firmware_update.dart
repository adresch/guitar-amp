import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../client/amp_client.dart';
import '../protocol/protocol.dart';

/// "Update amp firmware": the user picks the Daisy image (pocket_amp.bin), the app sends it, the
/// amp checks and installs it, restarts, and the app connects again. The amp keeps its current
/// firmware if anything goes wrong before the install.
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
      say('That is the Bluetooth (ESP32) firmware. Pick the amp firmware, pocket_amp.bin.');
      return;
    case null:
      say('"${file.name}" is not an amp firmware file.');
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
