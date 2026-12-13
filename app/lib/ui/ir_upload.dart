import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../client/amp_client.dart';
import '../protocol/protocol.dart';
import 'common.dart';

/// Lets the user pick a WAV impulse response, converts it and uploads it to the amp with a
/// progress dialog. When [selectInSlot] is given, that Cab block switches to the new IR.
Future<void> pickAndUploadIr(BuildContext context, AmpClient c, {int? selectInSlot}) async {
  final messenger = ScaffoldMessenger.of(context);
  if (!c.filesSupported) {
    messenger.showSnackBar(const SnackBar(content: Text('Update the amp firmware to upload IRs.')));
    return;
  }
  final file = await FilePicker.pickFile(type: FileType.custom, allowedExtensions: ['wav', 'pair']);
  if (file == null || !context.mounted) return;
  final bytes = await file.readAsBytes();
  if (!context.mounted) return;
  final name = file.name.replaceAll(RegExp(r'\.(wav|pair)$', caseSensitive: false), '');

  final progress = ValueNotifier<double>(0);
  showDialog<void>(
    context: context,
    barrierDismissible: false,
    builder: (_) => AlertDialog(
      title: Text('Uploading "$name"'),
      content: ValueListenableBuilder<double>(
        valueListenable: progress,
        builder: (_, v, __) => LinearProgressIndicator(value: v == 0 ? null : v),
      ),
    ),
  );
  try {
    final id = await c.uploadIr(name, bytes, onProgress: (v) => progress.value = v);
    if (selectInSlot != null) {
      final d = c.block(c.edit!.slots[selectInSlot].typeId);
      final i = d?.paramIndex('ir') ?? -1;
      if (i >= 0) {
        c.setParam(selectInSlot, i, id.toDouble());
        c.commitParam();
      }
    }
    messenger.showSnackBar(SnackBar(content: Text('"$name" is on the amp')));
  } catch (e) {
    messenger.showSnackBar(SnackBar(content: Text('Upload failed: $e')));
  } finally {
    if (context.mounted) Navigator.of(context, rootNavigator: true).pop();
    progress.dispose();
  }
}

/// "Speaker IR" chooser for the Cab block in [slot]: the built-in model or an uploaded IR.
class IrSelector extends StatelessWidget {
  const IrSelector({super.key, required this.slot});
  final int slot;

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final d = c.block(c.edit!.slots[slot].typeId)!;
    final i = d.paramIndex('ir');
    if (i < 0) return const SizedBox.shrink();
    final current = c.edit!.slots[slot].values[i].round();
    final items = <DropdownMenuItem<int>>[
      const DropdownMenuItem(value: 0, child: Text('Built-in cab model')),
      for (final f in c.irs) DropdownMenuItem(value: f.id, child: Text(f.name, overflow: TextOverflow.ellipsis)),
      if (current != 0 && !c.irs.any((f) => f.id == current))
        DropdownMenuItem(value: current, child: Text(c.irName(current))),
    ];
    final missing = c.irMissing(current);
    final selector = Row(children: [
      const SizedBox(width: 110, child: Text('Speaker IR', style: TextStyle(color: Palette.muted))),
      Expanded(
        child: DropdownButton<int>(
          isExpanded: true,
          value: current,
          items: items,
          onChanged: (v) {
            if (v == null) return;
            c.setParam(slot, i, v.toDouble());
            c.commitParam();
          },
        ),
      ),
      IconButton(
        tooltip: 'Upload an IR (WAV)',
        icon: const Icon(Icons.upload_file),
        onPressed: () => pickAndUploadIr(context, c, selectInSlot: slot),
      ),
    ]);
    if (!missing) return selector;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      selector,
      const MissingIrNote(text: 'This IR is no longer on the amp, so the built-in cab model plays instead. '
          'Upload the file again or pick another IR.'),
    ]);
  }
}

/// Amber warning line for presets whose cab IR was deleted.
class MissingIrNote extends StatelessWidget {
  const MissingIrNote({super.key, required this.text});
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Icon(Icons.warning_amber_rounded, size: 16, color: Color(0xFFE0A040)),
          const SizedBox(width: 6),
          Expanded(child: Text(text, style: const TextStyle(color: Color(0xFFE0A040), fontSize: 12))),
        ]),
      );
}

String formatIrSize(AmpFile f) => '${(f.size / 1024).toStringAsFixed(1)} KB';
