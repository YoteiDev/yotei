import 'package:flutter/material.dart';
import 'package:webview_flutter/webview_flutter.dart';

class SsoPage extends StatefulWidget {
  const SsoPage({super.key, required this.serverUrl});

  final String serverUrl;

  @override
  State<SsoPage> createState() => _SsoPageState();
}

class _SsoPageState extends State<SsoPage> {
  late final WebViewController _controller;
  bool _handled = false;

  @override
  void initState() {
    super.initState();
    final callbackPrefix = '${widget.serverUrl}/v1/auth/oidc/callback';
    _controller = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setNavigationDelegate(
        NavigationDelegate(
          onNavigationRequest: (request) {
            final uri = Uri.parse(request.url);
            if (request.url.startsWith(callbackPrefix)) {
              final code = uri.queryParameters['code'];
              if (code != null && !_handled) {
                _handled = true;
                Navigator.of(context).pop(code);
              }
              return NavigationDecision.prevent;
            }
            return NavigationDecision.navigate;
          },
        ),
      )
      ..loadRequest(Uri.parse('${widget.serverUrl}/v1/auth/oidc/login'));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('SSO-Anmeldung')),
      body: WebViewWidget(controller: _controller),
    );
  }
}
