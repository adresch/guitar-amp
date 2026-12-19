import 'package:http/http.dart' as http;

/// In the browser the page and the API share the server's certificate, which the user already accepted.
http.Client makeHttpClient(String trustedHost) => http.Client();
