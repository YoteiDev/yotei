import 'dart:convert';

import 'package:passkeys/authenticator.dart';
import 'package:passkeys/types.dart';

class PasskeyHelper {
  final PasskeyAuthenticator _authenticator = PasskeyAuthenticator();

  Future<Map<String, dynamic>> register(Map<String, dynamic> options) async {
    // Server liefert {"publicKey": {...}, "challenge_id": ...} — das passkeys-Paket erwartet nur publicKey
    final raw = options['publicKey'] is Map<String, dynamic>
        ? options['publicKey'] as Map<String, dynamic>
        : options;
    final res = await _authenticator.register(RegisterRequestType.fromJson(raw));
    return jsonDecode(jsonEncode(res)) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> authenticate(Map<String, dynamic> options) async {
    final raw = options['publicKey'] is Map<String, dynamic>
        ? options['publicKey'] as Map<String, dynamic>
        : options;
    final res = await _authenticator.authenticate(
      AuthenticateRequestType.fromJson(
        raw,
        mediation: MediationType.Optional,
        preferImmediatelyAvailableCredentials: false,
      ),
    );
    return jsonDecode(jsonEncode(res)) as Map<String, dynamic>;
  }
}
