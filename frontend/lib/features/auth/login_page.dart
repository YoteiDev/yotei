import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/auth_controller.dart';
import '../../core/passkey_helper.dart';
import 'sso_page.dart';

class LoginPage extends StatefulWidget {
  const LoginPage({super.key});

  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  final _serverController = TextEditingController();
  final _emailController = TextEditingController();
  final _passwordController = TextEditingController();
  final _otpController = TextEditingController();
  bool _loading = false;
  bool _ssoLoading = false;
  bool _passkeyLoading = false;
  bool _otpRequired = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    final auth = context.read<AuthController>();
    auth.storage.serverUrl().then((url) {
      if (url != null && mounted) {
        _serverController.text = url;
      }
    });
  }

  @override
  void dispose() {
    _serverController.dispose();
    _emailController.dispose();
    _passwordController.dispose();
    _otpController.dispose();
    super.dispose();
  }

  Future<void> _login() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      await context.read<AuthController>().login(
            _serverController.text,
            _emailController.text.trim(),
            _passwordController.text,
            otpCode: _otpRequired ? _otpController.text.trim() : null,
          );
    } on ApiException catch (e) {
      if (e.statusCode == 401 && e.detail == 'otp_required') {
        setState(() {
          _otpRequired = true;
          _error = 'Zwei-Faktor-Code erforderlich';
        });
      } else {
        setState(() => _error = e.detail);
      }
    } catch (e) {
      setState(() => _error = e.toString());
    } finally {
      if (mounted) {
        setState(() => _loading = false);
      }
    }
  }

  Future<void> _sso() async {
    final server = ApiClient.normalizeServerUrl(_serverController.text);
    if (server.isEmpty || server == 'https://') {
      setState(() => _error = 'Bitte zuerst die Server-URL eingeben');
      return;
    }
    setState(() => _ssoLoading = true);
    final code = await Navigator.of(context).push<String>(
      MaterialPageRoute(builder: (_) => SsoPage(serverUrl: server)),
    );
    setState(() => _ssoLoading = false);
    if (code == null || !mounted) {
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final auth = context.read<AuthController>();
      await auth.storage.setServerUrl(server);
      auth.api = ApiClient(serverUrl: server);
      await auth.loginWithOidcCode(code);
    } on ApiException catch (e) {
      setState(() => _error = e.detail);
    } catch (e) {
      setState(() => _error = e.toString());
    } finally {
      if (mounted) {
        setState(() => _loading = false);
      }
    }
  }

  Future<void> _passkeyLogin() async {
    final server = ApiClient.normalizeServerUrl(_serverController.text);
    if (server.isEmpty || server == 'https://') {
      setState(() => _error = 'Bitte zuerst die Server-URL eingeben');
      return;
    }
    final email = _emailController.text.trim();
    if (email.isEmpty) {
      setState(() => _error = 'Bitte zuerst die E-Mail eingeben');
      return;
    }
    setState(() {
      _passkeyLoading = true;
      _error = null;
    });
    final auth = context.read<AuthController>();
    try {
      final client = ApiClient(serverUrl: server);
      final options = await client.post('/v1/auth/passkey/login/options', body: {'email': email})
          as Map<String, dynamic>;
      final challengeId = options.remove('challenge_id')?.toString();
      final credential = await PasskeyHelper().authenticate(options);
      final resp = await client.post('/v1/auth/passkey/login', body: {
        'email': email,
        'challenge_id': challengeId,
        'credential': credential,
      });
      await auth.loginWithAccessToken(server, resp['access_token'] as String);
    } on ApiException catch (e) {
      setState(() => _error = e.detail);
    } catch (e) {
      setState(() => _error = e.toString());
    } finally {
      if (mounted) {
        setState(() => _passkeyLoading = false);
      }
    }
  }

  Future<void> _forgotPassword() async {
    final server = ApiClient.normalizeServerUrl(_serverController.text);
    if (server.isEmpty || server == 'https://') {
      setState(() => _error = 'Bitte zuerst die Server-URL eingeben');
      return;
    }
    final client = ApiClient(serverUrl: server);
    try {
      final config = await client.get('/v1/auth/server-config') as Map<String, dynamic>;
      if (config['mail_configured'] != true) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text('Passwort-Reset nicht möglich — E-Mail-Versand (SMTP) ist nicht konfiguriert.'),
            ),
          );
        }
        return;
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _error = e.detail);
      }
      return;
    }
    final email = _emailController.text.trim();
    if (email.isEmpty) {
      setState(() => _error = 'Bitte zuerst die E-Mail eingeben');
      return;
    }
    try {
      await client.post('/v1/auth/password-reset/request', body: {'email': email});
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Falls die Adresse existiert, wurde ein Reset-Link versendet.')),
        );
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _error = e.detail);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 400),
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Icon(Icons.flight_takeoff, size: 64, color: Theme.of(context).colorScheme.primary),
                const SizedBox(height: 8),
                Text(
                  'Yotei',
                  textAlign: TextAlign.center,
                  style: Theme.of(context).textTheme.headlineMedium,
                ),
                const SizedBox(height: 32),
                AutofillGroup(
                  child: Column(
                    children: [
                      TextField(
                        controller: _serverController,
                        decoration: const InputDecoration(
                          labelText: 'Server',
                          hintText: 'https://yotei.example.com',
                          prefixIcon: Icon(Icons.dns),
                        ),
                        keyboardType: TextInputType.url,
                        autocorrect: false,
                        autofillHints: const [AutofillHints.url],
                        textInputAction: TextInputAction.next,
                      ),
                      const SizedBox(height: 12),
                      TextField(
                        controller: _emailController,
                        decoration: const InputDecoration(
                          labelText: 'E-Mail',
                          prefixIcon: Icon(Icons.email),
                        ),
                        keyboardType: TextInputType.emailAddress,
                        autocorrect: false,
                        autofillHints: const [AutofillHints.email],
                        textInputAction: TextInputAction.next,
                      ),
                      const SizedBox(height: 12),
                      TextField(
                        controller: _passwordController,
                        decoration: const InputDecoration(
                          labelText: 'Passwort',
                          prefixIcon: Icon(Icons.lock),
                        ),
                        obscureText: true,
                        autofillHints: const [AutofillHints.password],
                        textInputAction: _otpRequired ? TextInputAction.next : TextInputAction.done,
                        onSubmitted: (_) => _login(),
                      ),
                      if (_otpRequired) ...[
                        const SizedBox(height: 12),
                        TextField(
                          controller: _otpController,
                          decoration: const InputDecoration(
                            labelText: 'Zwei-Faktor-Code',
                            prefixIcon: Icon(Icons.pin),
                          ),
                          keyboardType: TextInputType.number,
                          autofillHints: const [AutofillHints.oneTimeCode],
                          textInputAction: TextInputAction.done,
                          onSubmitted: (_) => _login(),
                        ),
                      ],
                    ],
                  ),
                ),
                if (_error != null) ...[
                  const SizedBox(height: 12),
                  Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                ],
                const SizedBox(height: 20),
                FilledButton.icon(
                  onPressed: _loading ? null : _login,
                  icon: _loading
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.login),
                  label: const Text('Anmelden'),
                ),
                const SizedBox(height: 12),
                TextButton(
                  onPressed: _loading ? null : _forgotPassword,
                  child: const Text('Passwort vergessen?'),
                ),
                const SizedBox(height: 12),
                OutlinedButton.icon(
                  onPressed: (_loading || _ssoLoading) ? null : _sso,
                  icon: _ssoLoading
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.verified_user),
                  label: const Text('Mit SSO anmelden'),
                ),
                const SizedBox(height: 12),
                OutlinedButton.icon(
                  onPressed: (_loading || _ssoLoading || _passkeyLoading) ? null : _passkeyLogin,
                  icon: _passkeyLoading
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.vpn_key),
                  label: const Text('Mit Passkey anmelden'),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
