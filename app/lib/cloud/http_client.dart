// HTTP client for the Pocket amp server. Web: the browser's own (it handles the certificate).
// Phone/desktop: accepts the server's self-signed certificate, but only for the server's own host.
export 'http_client_web.dart' if (dart.library.io) 'http_client_io.dart';
