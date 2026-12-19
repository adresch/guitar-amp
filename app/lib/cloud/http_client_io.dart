import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:http/io_client.dart';

/// The server on the LAN uses a self-signed certificate. Accept a certificate the system doesn't trust
/// only from the host the user typed in as their server, never from anywhere else.
http.Client makeHttpClient(String trustedHost) {
  final c = HttpClient()
    ..connectionTimeout = const Duration(seconds: 10)
    // Drop idle connections before the server does (uvicorn closes them after its keep-alive timeout);
    // reusing one the server already closed fails with "Connection closed before full header was received".
    ..idleTimeout = const Duration(seconds: 3)
    ..badCertificateCallback = (cert, host, port) => trustedHost.isNotEmpty && host == trustedHost;
  return IOClient(c);
}
