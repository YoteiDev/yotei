import 'dart:convert';

import 'package:passkeys/authenticator.dart';
import 'package:passkeys/types.dart';

class PasskeyHelper {
  final PasskeyAuthenticator _authenticator = PasskeyAuthenticator();

  Future<Map<String, dynamic>> register(Map<String, dynamic> options) async {
    final res = await _authenticator.register(RegisterRequestType.fromJson(options));
    return jsonDecode(jsonEncode(res)) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> authenticate(Map<String, dynamic> options) async {
    final res = await _authenticator.authenticate(
      AuthenticateRequestType.fromJson(
        options,
        mediation: MediationType.Optional,
        preferImmediatelyAvailableCredentials: false,
      ),
    );
    return jsonDecode(jsonEncode(res)) as Map<String, dynamic>;
  }
}
