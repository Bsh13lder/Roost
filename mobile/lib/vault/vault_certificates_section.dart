import 'package:intl/intl.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../theme/tokens.dart';
import '../util/app_time.dart';
import '../widgets/profile_kit.dart';
import 'vault_models.dart';
import 'vault_repo.dart';

const vaultCertificatesTitle = 'Certificates';
const vaultCertificatesAddNote = 'Add a certificate from Roost on your Mac.';

/// "Expires 7 Nov 2027" on the account's clock ('' when unknown).
String certificateExpiryLine(VaultCertificate cert) => cert.notAfter.isEmpty
    ? ''
    : 'Expires ${DateFormat('d MMM yyyy').format(appMoment(parseServerTime(cert.notAfter)))}';

/// "ANA GARCIA LOPEZ · Expires 7 Nov 2027", leaving out an empty part.
String certificateHolderLine(VaultCertificate cert) => [
  cert.holder,
  certificateExpiryLine(cert),
].where((part) => part.isNotEmpty).join(' · ');

/// Vault: certificates on the phone (C2, 2026-12-03): each certificate's
/// label, holder, expiry and Use on sites, with Delete. No Add here: the
/// file lives on the Mac.
class VaultCertificatesSection extends ConsumerWidget {
  const VaultCertificatesSection({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final certs = ref.watch(vaultCertificatesProvider);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const _Heading(vaultCertificatesTitle),
        ...certs.when(
          data: (rows) => [
            for (final cert in rows) _CertificateRow(cert: cert),
          ],
          error: (e, _) => [
            _Pad(Quiet(describe(e), bad: true)),
            TextButton(
              key: const Key('vault-certs-retry'),
              onPressed: () => ref.invalidate(vaultCertificatesProvider),
              child: const Text('Try again'),
            ),
          ],
          loading: () => const [Center(child: CircularProgressIndicator())],
        ),
        const _Pad(Quiet(vaultCertificatesAddNote)),
      ],
    );
  }
}

const _rowPadding = EdgeInsets.symmetric(horizontal: Tokens.space3);
const _subtleStyle = TextStyle(
  color: Tokens.textSecondary,
  fontSize: Tokens.fsLabel,
);

class _Pad extends StatelessWidget {
  const _Pad(this.child);

  final Widget child;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: Tokens.space4),
    child: child,
  );
}

class _Heading extends StatelessWidget {
  const _Heading(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(
      Tokens.space4,
      Tokens.space3,
      Tokens.space4,
      Tokens.space1,
    ),
    child: Text(text, style: Theme.of(context).textTheme.titleSmall),
  );
}

class _CertificateRow extends ConsumerWidget {
  const _CertificateRow({required this.cert});

  final VaultCertificate cert;

  String get _name => cert.label.isEmpty ? 'this' : 'the ${cert.label}';

  Future<void> _delete(BuildContext context, WidgetRef ref) async {
    if (!await confirm(
      context,
      'Delete $_name certificate?',
      'Delete',
      body:
          'Roost forgets this certificate. Add it again from Roost on your Mac.',
    )) {
      return;
    }
    if (!context.mounted) return;
    final ok = await attempt(
      context,
      () => ref.read(vaultCertificatesRepoProvider).delete(cert.id),
    );
    if (ok) ref.invalidate(vaultCertificatesProvider);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final holder = certificateHolderLine(cert);
    return InfoCard(
      children: [
        ListTile(
          contentPadding: _rowPadding,
          title: Text(cert.label),
          subtitle: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (holder.isNotEmpty) Text(holder, style: _subtleStyle),
              if (cert.sites.isNotEmpty)
                Text('Use on ${cert.sites.join(', ')}', style: _subtleStyle),
            ],
          ),
          trailing: TextButton(
            key: Key('vault-cert-delete-${cert.id}'),
            onPressed: () => _delete(context, ref),
            child: const Text(
              'Delete',
              style: TextStyle(color: Tokens.dangerText),
            ),
          ),
        ),
      ],
    );
  }
}
