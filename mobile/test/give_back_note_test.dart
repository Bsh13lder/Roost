import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/api_client.dart';
import 'package:roost_mobile/computer/computer_api.dart';
import 'package:roost_mobile/computer/done_forms.dart';

import 'fake_adapter.dart';

ComputerApi _api(FakeAdapter adapter) => ComputerApi(ApiClient(
      connection: () =>
          const Connection(baseUrl: 'http://127.0.0.1:18800', token: 't'),
      onUnauthorized: () {},
      adapter: adapter,
    ));

Future<
    ({
      List<(String?, bool?, String?)> calls,
    })> _pumpForm(WidgetTester tester, {bool signIn = false}) async {
  final calls = <(String?, bool?, String?)>[];
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: SingleChildScrollView(
        child: GiveBackForm(
          host: 'shop.example',
          signIn: signIn,
          busy: false,
          error: null,
          onConfirm: (a, k, n) => calls.add((a, k, n)),
          onBack: () {},
        ),
      ),
    ),
  ));
  return (calls: calls);
}

void main() {
  testWidgets('the note goes with Give it back, trimmed', (tester) async {
    final form = await _pumpForm(tester);
    await tester.enterText(
        find.widgetWithText(TextField, 'What should the bot know? (optional)'),
        '  Use the blue one  ');
    await tester.tap(find.text('Give it back'));
    await tester.pump();
    expect(form.calls, [(null, null, 'Use the blue one')]);
  });

  testWidgets('no note sends none', (tester) async {
    final form = await _pumpForm(tester);
    await tester.tap(find.text('Give it back'));
    await tester.pump();
    expect(form.calls, [(null, null, null)]);
  });

  testWidgets('a note over the cap is refused', (tester) async {
    final form = await _pumpForm(tester);
    await tester.enterText(
        find.widgetWithText(TextField, 'What should the bot know? (optional)'),
        'a' * (giveBackNoteMaxChars + 1));
    await tester.tap(find.text('Give it back'));
    await tester.pump();
    expect(form.calls, isEmpty);
    expect(find.textContaining('$giveBackNoteMaxChars characters'),
        findsOneWidget);
  });

  test('giveBack and clearStuck send the note only when given', () async {
    final adapter = FakeAdapter((_) => FakeAdapter.json({}));
    final api = _api(adapter);
    await api.giveBack('b1', note: 'hi');
    await api.giveBack('b1');
    await api.clearStuck('c1', note: 'hi', keep: true);
    expect(adapter.requests[0].data, {'note': 'hi'});
    expect(adapter.requests[1].data, isNull);
    expect(adapter.requests[2].data, {'note': 'hi', 'keep': true});
  });
}
