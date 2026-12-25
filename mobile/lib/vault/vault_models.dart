/// One saved login in Vault: passwords (owner, 2026-11-08). The server never
/// sends a password, so there is no field for one here.
class SavedLogin {
  const SavedLogin({
    required this.id,
    required this.host,
    required this.username,
    required this.always,
    required this.createdAt,
    required this.updatedAt,
    this.lastUsedAt,
  });

  final String id;
  final String host;
  final String username;

  /// Your standing OK: Roost types it on this site with no Ask card.
  final bool always;
  final String createdAt;
  final String updatedAt;
  final String? lastUsedAt;

  factory SavedLogin.fromJson(Map<String, dynamic> json) => SavedLogin(
        id: json['id'] as String,
        host: json['host'] as String? ?? '',
        username: json['username'] as String? ?? '',
        always: json['always'] == true,
        createdAt: json['created_at'] as String? ?? '',
        updatedAt: json['updated_at'] as String? ?? '',
        lastUsedAt: json['last_used_at'] as String?,
      );

  SavedLogin copyWith({bool? always}) => SavedLogin(
        id: id,
        host: host,
        username: username,
        always: always ?? this.always,
        createdAt: createdAt,
        updatedAt: updatedAt,
        lastUsedAt: lastUsedAt,
      );

  @override
  String toString() => 'SavedLogin($id, $host)';
}

/// What Save a password sends: the one place a password is held, briefly.
class NewLogin {
  const NewLogin({required this.host, required this.username, required this.password});

  final String host;
  final String username;
  final String password;

  Map<String, dynamic> toJson() =>
      {'host': host, 'username': username, 'password': password};

  @override
  String toString() => 'NewLogin($host)';
}

/// One certificate in Vault: certificates (2026-12-03). The server never
/// sends the file, its key or a password; adding one is on the Mac.
class VaultCertificate {
  const VaultCertificate({
    required this.id,
    required this.label,
    required this.holder,
    required this.issuer,
    required this.sites,
    required this.notAfter,
    required this.createdAt,
    this.lastUsedAt,
  });

  final String id;
  final String label;

  /// The holder's name (the certificate's subject).
  final String holder;
  final String issuer;

  /// Use on: the sites a bot may use it on.
  final List<String> sites;

  /// The expiry, a UTC ISO timestamp ('' when the server left it out).
  final String notAfter;
  final String createdAt;
  final String? lastUsedAt;

  factory VaultCertificate.fromJson(Map<String, dynamic> json) {
    final sites = json['sites'];
    return VaultCertificate(
      id: json['id'] as String? ?? '',
      label: json['label'] as String? ?? '',
      holder: json['holder'] as String? ?? '',
      issuer: json['issuer'] as String? ?? '',
      sites: List.unmodifiable(
          sites is List ? sites.whereType<String>() : const <String>[]),
      notAfter: json['not_after'] as String? ?? '',
      createdAt: json['created_at'] as String? ?? '',
      lastUsedAt: json['last_used_at'] as String?,
    );
  }

  @override
  String toString() => 'VaultCertificate($id)';
}
