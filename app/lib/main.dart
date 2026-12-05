import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import 'client/amp_client.dart';
import 'ui/common.dart';
import 'ui/screens/amp_screen.dart';
import 'ui/screens/connect_screen.dart';
import 'ui/screens/device_screen.dart';
import 'ui/screens/library_screen.dart';
import 'ui/screens/presets_screen.dart';
import 'ui/screens/tuner_screen.dart';

void main() {
  // Fonts ship inside the app (assets/google_fonts), so it looks right offline.
  GoogleFonts.config.allowRuntimeFetching = false;
  runApp(PocketAmpApp(client: AmpClient()));
}

class PocketAmpApp extends StatelessWidget {
  const PocketAmpApp({super.key, required this.client});
  final AmpClient client;

  @override
  Widget build(BuildContext context) {
    return AmpScope(
      client: client,
      child: ListenableBuilder(
        listenable: client,
        builder: (context, _) {
          final accent = client.isReady ? client.accent : const Color(0xFFE0A54A);
          return MaterialApp(
            title: 'Pocket amp',
            debugShowCheckedModeBanner: false,
            theme: ThemeData(
              brightness: Brightness.dark,
              scaffoldBackgroundColor: Palette.bg,
              colorScheme: ColorScheme.dark(primary: accent, secondary: accent, surface: Palette.bg),
              textTheme: GoogleFonts.interTextTheme(ThemeData.dark().textTheme)
                  .apply(bodyColor: Palette.text, displayColor: Palette.text),
              appBarTheme: const AppBarTheme(backgroundColor: Palette.bg, elevation: 0),
              chipTheme: const ChipThemeData(backgroundColor: Palette.card, side: BorderSide.none),
              useMaterial3: true,
            ),
            home: client.isReady ? const HomeShell() : const ConnectScreen(),
          );
        },
      ),
    );
  }
}

class HomeShell extends StatefulWidget {
  const HomeShell({super.key});
  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int tab = 1;

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final pages = [
      PresetsScreen(onOpened: () => setState(() => tab = 1)),
      const AmpScreen(),
      const TunerScreen(),
      const LibraryScreen(),
      DeviceScreen(onDisconnect: c.disconnect),
    ];
    return Scaffold(
      body: SafeArea(child: pages[tab]),
      bottomNavigationBar: NavigationBar(
        backgroundColor: const Color(0xFF0C0B0A),
        indicatorColor: c.accent.withValues(alpha: 0.2),
        selectedIndex: tab,
        onDestinationSelected: (i) => setState(() => tab = i),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.list), label: 'Presets'),
          NavigationDestination(icon: Icon(Icons.tune), label: 'Amp'),
          NavigationDestination(icon: Icon(Icons.music_note_outlined), label: 'Tuner'),
          NavigationDestination(icon: Icon(Icons.library_music_outlined), label: 'Library'),
          NavigationDestination(icon: Icon(Icons.settings_outlined), label: 'Device'),
        ],
      ),
    );
  }
}
