import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import 'client/amp_client.dart';
import 'client/auto_connect.dart';
import 'ui/common.dart';
import 'ui/screens/amp_screen.dart';
import 'ui/screens/connect_screen.dart';
import 'ui/screens/device_screen.dart';
import 'ui/screens/library_screen.dart';
import 'ui/screens/presets_screen.dart';
import 'ui/screens/songs_screen.dart';
import 'ui/screens/tuner_screen.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await AutoConnect.instance.load();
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
      SongsScreen(onLoaded: () => setState(() => tab = 1)),
      const LibraryScreen(),
      DeviceScreen(onDisconnect: () {
        AutoConnect.instance.pause();   // the user chose to leave: don't connect straight back
        c.disconnect();
      }),
    ];
    if (isWide(context)) return _wide(context, c, pages);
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
          NavigationDestination(icon: Icon(Icons.auto_awesome_outlined), label: 'Songs'),
          NavigationDestination(icon: Icon(Icons.library_music_outlined), label: 'Library'),
          NavigationDestination(icon: Icon(Icons.settings_outlined), label: 'Device'),
        ],
      ),
    );
  }

  /// Computer layout: a navigation rail on the left. "Presets" and "Amp" become one page, with the
  /// preset list as a fixed column next to the amp; the other pages are capped in width and centred.
  Widget _wide(BuildContext context, AmpClient c, List<Widget> pages) {
    final rail = tab == 0 ? 0 : tab - 1;   // rail: 0 Amp (with presets), 1 Tuner, 2 Songs, 3 Library, 4 Device
    final extended = MediaQuery.sizeOf(context).width >= 1280;
    final Widget body = rail == 0
        ? Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            SizedBox(width: 360, child: PresetsScreen(onOpened: () {})),
            const VerticalDivider(width: 1, color: Palette.card),
            Expanded(child: MaxWidth(maxWidth: 1000, child: Padding(padding: const EdgeInsets.only(top: 12), child: pages[1]))),
          ])
        : MaxWidth(maxWidth: 820, child: Padding(padding: const EdgeInsets.only(top: 12), child: pages[tab]));
    return Scaffold(
      body: SafeArea(
        child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          NavigationRail(
            backgroundColor: const Color(0xFF0C0B0A),
            indicatorColor: c.accent.withValues(alpha: 0.2),
            extended: extended,
            minExtendedWidth: 200,
            labelType: extended ? NavigationRailLabelType.none : NavigationRailLabelType.all,
            leading: Padding(
              padding: const EdgeInsets.symmetric(vertical: 16),
              child: Icon(Icons.graphic_eq, color: c.accent, size: 28),
            ),
            selectedIndex: rail,
            onDestinationSelected: (i) => setState(() => tab = i + 1),
            destinations: const [
              NavigationRailDestination(icon: Icon(Icons.tune), label: Text('Amp & presets')),
              NavigationRailDestination(icon: Icon(Icons.music_note_outlined), label: Text('Tuner')),
              NavigationRailDestination(icon: Icon(Icons.auto_awesome_outlined), label: Text('Songs')),
              NavigationRailDestination(icon: Icon(Icons.library_music_outlined), label: Text('Library')),
              NavigationRailDestination(icon: Icon(Icons.settings_outlined), label: Text('Device')),
            ],
          ),
          Expanded(child: body),
        ]),
      ),
    );
  }
}
