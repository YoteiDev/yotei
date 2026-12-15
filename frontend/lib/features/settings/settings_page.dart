import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/auth_controller.dart';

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
  bool _loading = true;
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
      final me = await api.get('/v1/auth/me');
      final notifs = await api.get('/v1/auth/me/notifications');
      _locale = await auth.storage.locale();
      _biometricEnabled = await auth.storage.biometricEnabled();
      if (mounted) {
        setState(() {
          _nameController.text = me['name']?.toString() ?? '';
          _currency = me['default_currency']?.toString() ?? 'EUR';
          _biometricEnabled = _biometricEnabled && auth.biometricAvailable;
          _notifications = {
            'email': notifs['email'] as bool? ?? true,
            'push': notifs['push'] as bool? ?? true,
            'reminders': notifs['reminders'] as bool? ?? true,
            'invites': notifs['invites'] as bool? ?? true,
          };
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

  @override
  void dispose() {
    _nameController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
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
