import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';
import 'package:qr_flutter/qr_flutter.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/api_client.dart';
import '../../core/auth_controller.dart';
import '../../core/passkey_helper.dart';

const List<String> kCurrencies = ['EUR', 'USD', 'CHF', 'GBP', 'JPY', 'SEK', 'NOK', 'DKK', 'PLN', 'CZK'];
const List<String> kLocales = ['de', 'en'];

class SettingsPage extends StatefulWidget {
  const SettingsPage({super.key});

  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  final _nameController = TextEditingController();
  String _currency = 'EUR';
  String _locale = 'de';
  Map<String, bool> _notifications = const {};
  bool _biometricEnabled = false;
  bool _twoFaEnabled = false;
  List<dynamic> _passkeys = [];
  String _email = '';
  String _startView = 'home';
  String _theme = 'dark';
  bool _loading = true;
  List<Map<String, dynamic>> _outbox = [];
  bool _saving = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final auth = context.read<AuthController>();
    final api = auth.api!;
    try {
      final results = await Future.wait([
        api.get('/v1/auth/me'),
        api.get('/v1/auth/me/notifications'),
        api.get('/v1/auth/me/passkeys'),
        api.get('/v1/auth/me/prefs'),
        auth.storage.locale(),
        auth.storage.biometricEnabled(),
        auth.storage.theme(),
      ]);
      final me = results[0] as Map<String, dynamic>;
      final notifs = results[1] as Map<String, dynamic>;
      final passkeys = results[2] as List<dynamic>;
      final prefs = results[3] as Map<String, dynamic>;
      _locale = results[4] as String;
      _biometricEnabled = results[5] as bool;
      final storedTheme = results[6] as String;
      final outbox = await api.store.outboxItems();
      if (mounted) {
        setState(() {
          _nameController.text = me['name']?.toString() ?? '';
          _currency = me['default_currency']?.toString() ?? 'EUR';
          _email = me['email']?.toString() ?? '';
          _startView = prefs['start_view']?.toString() ?? 'home';
          _theme = prefs['theme']?.toString() ?? storedTheme;
          _biometricEnabled = _biometricEnabled && auth.biometricAvailable;
          _twoFaEnabled = me['totp_enabled'] as bool? ?? false;
          _passkeys = passkeys;
          _notifications = {
            'email': notifs['email'] as bool? ?? true,
            'push': notifs['push'] as bool? ?? true,
            'reminders': notifs['reminders'] as bool? ?? true,
            'invites': notifs['invites'] as bool? ?? true,
          };
          _outbox = outbox;
          _loading = false;
        });
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _error = e.detail;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _loading = false;
        });
      }
    }
  }

  Future<void> _syncNow() async {
    final api = context.read<AuthController>().api!;
    final messenger = ScaffoldMessenger.of(context);
    try {
      final n = await api.syncOutbox();
      if (mounted) {
        setState(() {});
        await _load();
        messenger.showSnackBar(SnackBar(content: Text(n > 0 ? '$n Änderung(en) synchronisiert' : 'Alles bereits synchronisiert')));
      }
    } on ApiException catch (e) {
      if (mounted) {
        messenger.showSnackBar(SnackBar(content: Text(e.detail)));
      }
    }
  }

  Future<void> _saveProfile() async {
    setState(() {
      _saving = true;
      _error = null;
    });
    final messenger = ScaffoldMessenger.of(context);
    try {
      final auth = context.read<AuthController>();
      final me = await auth.api!.patch('/v1/auth/me', body: {
        'name': _nameController.text.trim(),
        'default_currency': _currency,
      });
      await auth.storage.setLocale(_locale);
      auth.updateUser(me as Map<String, dynamic>);
      if (mounted) {
        messenger.showSnackBar(const SnackBar(content: Text('Profil gespeichert')));
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _error = e.detail);
      }
    } finally {
      if (mounted) {
        setState(() => _saving = false);
      }
    }
  }

  Future<void> _toggleNotification(String key, bool value) async {
    setState(() => _notifications = {..._notifications, key: value});
    try {
      await context.read<AuthController>().api!.put('/v1/auth/me/notifications', body: _notifications);
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _notifications = {..._notifications, key: !value};
          _error = e.detail;
        });
      }
    }
  }

  Future<void> _pickAvatar() async {
    final auth = context.read<AuthController>();
    final picker = ImagePicker();
    final picked = await picker.pickImage(source: ImageSource.gallery, maxWidth: 512, maxHeight: 512);
    if (picked == null) {
      return;
    }
    try {
      final bytes = await picked.readAsBytes();
      final resp = await auth.api!.uploadFile(
        '/v1/auth/me/avatar',
        'file',
        bytes,
        picked.name,
        picked.mimeType ?? 'image/jpeg',
      );
      final url = resp['avatar_url']?.toString();
      if (url != null) {
        await auth.setAvatarUrl(url);
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _error = e.detail);
      }
    }
  }

  Future<void> _changeEmail() async {
    final api = context.read<AuthController>().api!;
    final emailController = TextEditingController();
    final passwordController = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('E-Mail ändern'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              controller: emailController,
              decoration: const InputDecoration(labelText: 'Neue E-Mail', prefixIcon: Icon(Icons.email)),
              keyboardType: TextInputType.emailAddress,
              autofillHints: const [AutofillHints.email],
            ),
            const SizedBox(height: 12),
            TextField(
              controller: passwordController,
              decoration: const InputDecoration(labelText: 'Aktuelles Passwort', prefixIcon: Icon(Icons.lock)),
              obscureText: true,
              autofillHints: const [AutofillHints.password],
            ),
            const SizedBox(height: 8),
            const Text(
              'An die neue Adresse wird ein Bestätigungslink gesendet (nur wenn SMTP konfiguriert ist).',
              style: TextStyle(fontSize: 12),
            ),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Abbrechen')),
          FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('Änderung anfragen')),
        ],
      ),
    );
    if (ok != true || !mounted) {
      return;
    }
    try {
      final resp = await api.post('/v1/auth/me/email/change', body: {
        'new_email': emailController.text.trim(),
        'password': passwordController.text,
      });
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Bestätigung an ${resp['new_email']} gesendet — bitte Postfach prüfen.')),
        );
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _error = e.detail);
      }
    }
  }

  Future<void> _changePassword() async {
    final api = context.read<AuthController>().api!;
    final currentController = TextEditingController();
    final newController = TextEditingController();
    final repeatController = TextEditingController();
    final formKey = GlobalKey<FormState>();
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Passwort ändern'),
        content: Form(
          key: formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextFormField(
                controller: currentController,
                decoration: const InputDecoration(labelText: 'Aktuelles Passwort', prefixIcon: Icon(Icons.lock)),
                obscureText: true,
                autofillHints: const [AutofillHints.password],
                validator: (v) => (v == null || v.isEmpty) ? 'Pflichtfeld' : null,
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: newController,
                decoration: const InputDecoration(labelText: 'Neues Passwort', prefixIcon: Icon(Icons.lock_outline)),
                obscureText: true,
                autofillHints: const [AutofillHints.newPassword],
                validator: (v) => (v == null || v.length < 10) ? 'Mindestens 10 Zeichen' : null,
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: repeatController,
                decoration:
                    const InputDecoration(labelText: 'Neues Passwort wiederholen', prefixIcon: Icon(Icons.lock_outline)),
                obscureText: true,
                validator: (v) => v != newController.text ? 'Passwörter stimmen nicht überein' : null,
              ),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Abbrechen')),
          FilledButton(
            onPressed: () {
              if (formKey.currentState!.validate()) {
                Navigator.of(context).pop(true);
              }
            },
            child: const Text('Speichern'),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) {
      return;
    }
    try {
      await api.post('/v1/auth/me/password', body: {
        'current_password': currentController.text,
        'new_password': newController.text,
      });
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Passwort geändert')));
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _error = e.detail);
      }
    }
  }

  Future<void> _saveDisplay() async {
    final auth = context.read<AuthController>();
    try {
      await auth.api!.put('/v1/auth/me/prefs', body: {'start_view': _startView, 'theme': _theme});
      await auth.setTheme(_theme);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Darstellung gespeichert')));
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _error = e.detail);
      }
    }
  }

  Future<void> _setupTwoFa() async {
    final api = context.read<AuthController>().api!;
    try {
      final setup = await api.post('/v1/auth/me/2fa/setup') as Map<String, dynamic>;
      if (!mounted) {
        return;
      }
      final codeController = TextEditingController();
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('2FA einrichten'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('Scanne den QR-Code mit einer Authenticator-App oder öffne den Link direkt:'),
                const SizedBox(height: 8),
                Center(
                  child: QrImageView(
                    data: setup['otpauth_url']?.toString() ?? '',
                    size: 180,
                    backgroundColor: Colors.white,
                  ),
                ),
                const SizedBox(height: 8),
                InkWell(
                  onTap: () => launchUrl(Uri.parse(setup['otpauth_url']?.toString() ?? '')),
                  child: Text(
                    'In Authenticator-App öffnen',
                    style: TextStyle(color: Theme.of(context).colorScheme.primary, decoration: TextDecoration.underline),
                  ),
                ),
                const SizedBox(height: 8),
                SelectableText(
                  'Secret: ${setup['secret']?.toString() ?? ''}',
                  style: const TextStyle(fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: codeController,
                  decoration: const InputDecoration(labelText: 'Bestätigungscode', prefixIcon: Icon(Icons.pin)),
                  keyboardType: TextInputType.number,
                  autofillHints: const [AutofillHints.oneTimeCode],
                ),
              ],
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Abbrechen')),
            FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('Aktivieren')),
          ],
        ),
      );
      if (confirmed != true || !mounted) {
        return;
      }
      await api.post('/v1/auth/me/2fa/enable', body: {'code': codeController.text.trim()});
      if (mounted) {
        setState(() => _twoFaEnabled = true);
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('2FA aktiviert')));
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _error = e.detail);
      }
    }
  }

  Future<void> _disableTwoFa() async {
    final api = context.read<AuthController>().api!;
    final codeController = TextEditingController();
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('2FA deaktivieren'),
        content: TextField(
          controller: codeController,
          decoration: const InputDecoration(
            labelText: 'Aktueller OTP-Code (oder leer lassen und Passwort nutzen)',
            prefixIcon: Icon(Icons.pin),
          ),
          keyboardType: TextInputType.number,
          autofillHints: const [AutofillHints.oneTimeCode],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Abbrechen')),
          FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('Deaktivieren')),
        ],
      ),
    );
    if (confirmed != true || !mounted) {
      return;
    }
    try {
      final code = codeController.text.trim();
      await api.post('/v1/auth/me/2fa/disable', body: {if (code.isNotEmpty) 'code': code});
      if (mounted) {
        setState(() => _twoFaEnabled = false);
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('2FA deaktiviert')));
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _error = e.detail);
      }
    }
  }

  Future<void> _registerPasskey() async {
    final api = context.read<AuthController>().api!;
    try {
      final options = await api.post('/v1/auth/passkey/setup/options') as Map<String, dynamic>;
      final challengeId = options.remove('challenge_id')?.toString();
      final credential = await PasskeyHelper().register(options);
      await api.post('/v1/auth/passkey/setup', body: {'challenge_id': challengeId, 'credential': credential});
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Passkey registriert')));
        await _reloadPasskeys();
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _error = e.detail);
      }
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString());
      }
    }
  }

  Future<void> _deletePasskey(String credId) async {
    final api = context.read<AuthController>().api!;
    try {
      await api.delete('/v1/auth/me/passkeys/$credId');
      if (mounted) {
        await _reloadPasskeys();
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _error = e.detail);
      }
    }
  }

  Future<void> _reloadPasskeys() async {
    final api = context.read<AuthController>().api!;
    final passkeys = await api.get('/v1/auth/me/passkeys') as List<dynamic>;
    if (mounted) {
      setState(() => _passkeys = passkeys);
    }
  }

  @override
  void dispose() {
    _nameController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    final api = auth.api!;
    return Scaffold(
      appBar: AppBar(title: const Text('Einstellungen')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                if (_error != null)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                  ),
                Center(
                  child: Stack(
                    children: [
                      CircleAvatar(
                        radius: 48,
                        backgroundImage: auth.avatarUrl != null ? NetworkImage(auth.avatarUrl!) : null,
                        child: auth.avatarUrl == null
                            ? Text(
                                auth.displayName.isNotEmpty ? auth.displayName[0].toUpperCase() : '?',
                                style: Theme.of(context).textTheme.headlineMedium,
                              )
                            : null,
                      ),
                      Positioned(
                        right: 0,
                        bottom: 0,
                        child: IconButton.filledTonal(
                          tooltip: 'Avatar ändern',
                          onPressed: _pickAvatar,
                          icon: const Icon(Icons.edit),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 24),
                Text('Profil', style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 8),
                TextField(
                  controller: _nameController,
                  decoration: const InputDecoration(labelText: 'Name', prefixIcon: Icon(Icons.person)),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  value: _currency,
                  decoration: const InputDecoration(labelText: 'Standardwährung', prefixIcon: Icon(Icons.payments)),
                  items: [for (final c in kCurrencies) DropdownMenuItem(value: c, child: Text(c))],
                  onChanged: (v) => setState(() => _currency = v ?? _currency),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  value: _locale,
                  decoration: const InputDecoration(labelText: 'Sprache', prefixIcon: Icon(Icons.language)),
                  items: const [
                    DropdownMenuItem(value: 'de', child: Text('Deutsch')),
                    DropdownMenuItem(value: 'en', child: Text('English')),
                  ],
                  onChanged: (v) => setState(() => _locale = v ?? _locale),
                ),
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: _saving ? null : _saveProfile,
                  icon: const Icon(Icons.save),
                  label: const Text('Speichern'),
                ),
                const SizedBox(height: 24),
                Text('Offline & Sync', style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 8),
                Card(
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
                  child: Column(
                    children: [
                      ListTile(
                        leading: Icon(api.offline.value ? Icons.cloud_off : Icons.cloud_done,
                            color: api.offline.value ? Theme.of(context).colorScheme.tertiary : Colors.green),
                        title: Text(api.offline.value ? 'Offline' : 'Online'),
                        subtitle: Text(_outbox.isEmpty
                            ? 'Alle Änderungen synchronisiert'
                            : '${_outbox.length} Änderung(en) warten auf Synchronisation'),
                        trailing: FilledButton.icon(
                          onPressed: _syncNow,
                          icon: const Icon(Icons.sync),
                          label: const Text('Sync'),
                        ),
                      ),
                      for (final item in _outbox)
                        ListTile(
                          dense: true,
                          leading: const Icon(Icons.pending_actions, size: 20),
                          title: Text('${item['method']} ${item['path']}', style: const TextStyle(fontSize: 12)),
                          subtitle: Text(DateTime.fromMillisecondsSinceEpoch(item['created_at'] as int).toString().substring(0, 19)),
                        ),
                    ],
                  ),
                ),
                const SizedBox(height: 24),
                Text('Konto', style: Theme.of(context).textTheme.titleMedium),
                ListTile(
                  leading: const Icon(Icons.email),
                  title: const Text('E-Mail'),
                  subtitle: Text(_email),
                  trailing: OutlinedButton(onPressed: _changeEmail, child: const Text('Ändern')),
                ),
                ListTile(
                  leading: const Icon(Icons.lock),
                  title: const Text('Passwort'),
                  subtitle: const Text('Passwort ändern'),
                  trailing: OutlinedButton(onPressed: _changePassword, child: const Text('Ändern')),
                ),
                const SizedBox(height: 24),
                Text('Darstellung', style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 8),
                DropdownButtonFormField<String>(
                  value: _startView,
                  decoration: const InputDecoration(labelText: 'Beim Öffnen der App', prefixIcon: Icon(Icons.home)),
                  items: const [
                    DropdownMenuItem(value: 'home', child: Text('Home (Übersicht)')),
                    DropdownMenuItem(value: 'last_trip', child: Text('Zuletzt ausgewählte Reise')),
                    DropdownMenuItem(value: 'active_trip', child: Text('Aktuell laufende Reise')),
                  ],
                  onChanged: (v) => setState(() => _startView = v ?? _startView),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  value: _theme,
                  decoration: const InputDecoration(labelText: 'Design', prefixIcon: Icon(Icons.palette)),
                  items: const [
                    DropdownMenuItem(value: 'system', child: Text('System')),
                    DropdownMenuItem(value: 'dark', child: Text('Dunkel')),
                    DropdownMenuItem(value: 'light', child: Text('Hell')),
                  ],
                  onChanged: (v) => setState(() => _theme = v ?? _theme),
                ),
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: _saveDisplay,
                  icon: const Icon(Icons.save),
                  label: const Text('Darstellung speichern'),
                ),
                const SizedBox(height: 24),
                Text('Benachrichtigungen', style: Theme.of(context).textTheme.titleMedium),
                SwitchListTile(
                  title: const Text('E-Mail'),
                  value: _notifications['email'] ?? true,
                  onChanged: (v) => _toggleNotification('email', v),
                ),
                SwitchListTile(
                  title: const Text('Push'),
                  value: _notifications['push'] ?? true,
                  onChanged: (v) => _toggleNotification('push', v),
                ),
                SwitchListTile(
                  title: const Text('Erinnerungen'),
                  value: _notifications['reminders'] ?? true,
                  onChanged: (v) => _toggleNotification('reminders', v),
                ),
                SwitchListTile(
                  title: const Text('Einladungen'),
                  value: _notifications['invites'] ?? true,
                  onChanged: (v) => _toggleNotification('invites', v),
                ),
                const SizedBox(height: 24),
                Text('Sicherheit', style: Theme.of(context).textTheme.titleMedium),
                SwitchListTile(
                  title: const Text('Biometrisches Entsperren'),
                  subtitle: const Text('Beim Öffnen der App Biometrie verlangen (nach 1 Minute Inaktivität)'),
                  value: _biometricEnabled,
                  onChanged: !auth.biometricAvailable
                      ? null
                      : (v) async {
                          await auth.setBiometricEnabled(v);
                          if (mounted) {
                            setState(() => _biometricEnabled = v);
                          }
                        },
                ),
                if (!auth.biometricAvailable)
                  const Padding(
                    padding: EdgeInsets.only(left: 16, bottom: 8),
                    child: Text('Auf diesem Gerät nicht verfügbar.'),
                  ),
                ListTile(
                  leading: const Icon(Icons.verified_user),
                  title: const Text('Zwei-Faktor-Authentifizierung'),
                  subtitle: Text(_twoFaEnabled ? 'Aktiv (TOTP/OTP)' : 'Nicht aktiviert'),
                  trailing: _twoFaEnabled
                      ? OutlinedButton(onPressed: _disableTwoFa, child: const Text('Deaktivieren'))
                      : FilledButton.tonal(onPressed: _setupTwoFa, child: const Text('Einrichten')),
                ),
                ListTile(
                  leading: const Icon(Icons.vpn_key),
                  title: const Text('Passkeys'),
                  subtitle: Text('${_passkeys.length} registriert'),
                  trailing: FilledButton.tonal(onPressed: _registerPasskey, child: const Text('Hinzufügen')),
                ),
                for (final p in _passkeys)
                  ListTile(
                    dense: true,
                    contentPadding: const EdgeInsets.only(left: 40, right: 16),
                    leading: const Icon(Icons.vpn_key, size: 18),
                    title: Text('Passkey ${p['id'].toString().substring(0, 8)}…'),
                    subtitle: Text('erstellt: ${p['created_at'] ?? '?'}'),
                    trailing: IconButton(
                      tooltip: 'Entfernen',
                      onPressed: () => _deletePasskey(p['id'].toString()),
                      icon: const Icon(Icons.delete_outline),
                    ),
                  ),
                const SizedBox(height: 24),
                OutlinedButton.icon(
                  onPressed: () => context.read<AuthController>().logout(),
                  icon: const Icon(Icons.logout),
                  label: const Text('Abmelden'),
                ),
              ],
            ),
    );
  }
}
