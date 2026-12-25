import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/vault/vault_certificates_section.dart';
import 'package:roost_mobile/vault/vault_models.dart';
import 'package:roost_mobile/vault/vault_passwords_screen.dart';

import '../fake_adapter.dart';

// Vault: certificates on the phone (C2, 2026-12-03): the list shows each
// certificate's label, holder, expiry and Use on sites, Delete asks first,
// and adding one happens only on the Mac.
const _cert = {
  'id': 'c1',
  'label': 'FNMT personal',
  'holder': 'ANA GARCIA LOPEZ',
  'issuer': 'AC FNMT Usuarios',
  'sites': ['gob.es', 'seg-social.es'],
  'not_after': '2027-11-07T08:30:00+00:00',
  'created_at': '2026-12-01T10:00:00+00:00',
  'last_used_at': null,
};

Future<FakeAdapter> _pump(WidgetTester tester, FakeHandler certs) async {
  final adapter = FakeAdapter((o) => o.path.startsWith('/api/vault/certificates')
      ? certs(o)
      : FakeAdapter.json(<Object>[]));
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(MemorySessionStore()),
    httpAdapterProvider.overrideWithValue(adapter),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: const MaterialApp(home: VaultPasswordsScreen()),
  ));
  await tester.pumpAndSettle();
  return adapter;
}

void main() {
  test('a certificate reads its row', () {
    final cert = VaultCertificate.fromJson(_cert);
    expect(cert.id, 'c1');
    expect(cert.label, 'FNMT personal');
    expect(cert.holder, 'ANA GARCIA LOPEZ');
    expect(cert.issuer, 'AC FNMT Usuarios');
    expect(cert.sites, ['gob.es', 'seg-social.es']);
    expect(cert.notAfter, '2027-11-07T08:30:00+00:00');
    expect(cert.lastUsedAt, isNull);
  });

  test('a certificate row with missing or odd fields still reads', () {
    final cert = VaultCertificate.fromJson({'id': 'c2', 'sites': 'gob.es'});
    expect(cert.label, '');
    expect(cert.holder, '');
    expect(cert.issuer, '');
    expect(cert.sites, isEmpty);
    expect(cert.notAfter, '');
    final mixed = VaultCertificate.fromJson({
      'id': 'c3',
      'sites': ['gob.es', 7, null]
    });
    expect(mixed.sites, ['gob.es']);
    expect(() => mixed.sites.add('x'), throwsUnsupportedError);
  });

  test('the expiry line reads like the rest of the screen', () {
    expect(certificateExpiryLine(VaultCertificate.fromJson(_cert)),
        'Expires 7 Nov 2027');
    expect(certificateExpiryLine(VaultCertificate.fromJson({'id': 'c2'})), '');
  });

  testWidgets('the list shows label, holder, expiry and Use on sites',
      (tester) async {
    await _pump(tester, (o) => FakeAdapter.json([_cert]));
    expect(find.text('Certificates'), findsOneWidget);
    expect(find.text('FNMT personal'), findsOneWidget);
    expect(find.textContaining('ANA GARCIA LOPEZ'), findsOneWidget);
    expect(find.textContaining('Expires 7 Nov 2027'), findsOneWidget);
    expect(find.textContaining('Use on gob.es, seg-social.es'), findsOneWidget);
    expect(find.text(vaultCertificatesAddNote), findsOneWidget);
  });

  testWidgets('no certificates still says where to add one', (tester) async {
    final adapter = await _pump(tester, (o) => FakeAdapter.json(<Object>[]));
    expect(find.text(vaultCertificatesAddNote), findsOneWidget);
    expect(find.text('Add a certificate from Roost on your Mac.'), findsOneWidget);
    expect(adapter.requests.where((r) => r.method == 'POST'), isEmpty);
  });

  testWidgets('a failed list shows the friendly words and Try again', (tester) async {
    var calls = 0;
    await _pump(tester, (o) {
      calls++;
      return calls == 1
          ? FakeAdapter.json({'detail': 'Something went wrong.'}, status: 500)
          : FakeAdapter.json([_cert]);
    });
    final retry = find.byKey(const Key('vault-certs-retry'));
    expect(retry, findsOneWidget);
    await tester.tap(retry);
    await tester.pumpAndSettle();
    expect(find.text('FNMT personal'), findsOneWidget);
  });

  testWidgets('Delete asks first; Cancel keeps it', (tester) async {
    final adapter = await _pump(tester, (o) => FakeAdapter.json([_cert]));
    await tester.tap(find.byKey(const Key('vault-cert-delete-c1')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Delete the FNMT personal certificate'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(adapter.requests.where((r) => r.method == 'DELETE'), isEmpty);
    expect(find.text('FNMT personal'), findsOneWidget);
  });

  testWidgets('Delete asks first, then deletes', (tester) async {
    var gone = false;
    final adapter = await _pump(tester, (o) {
      if (o.method == 'DELETE') {
        gone = true;
        return FakeAdapter.json(null, status: 204);
      }
      return FakeAdapter.json(gone ? <Object>[] : [_cert]);
    });
    await tester.tap(find.byKey(const Key('vault-cert-delete-c1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delete').last);
    await tester.pumpAndSettle();
    expect(adapter.requests.where((r) => r.method == 'DELETE').single.path,
        '/api/vault/certificates/c1');
    expect(find.text('FNMT personal'), findsNothing);
  });
}
