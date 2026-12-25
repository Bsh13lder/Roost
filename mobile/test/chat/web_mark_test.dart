import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/chat/cards/card_base.dart';
import 'package:roost_mobile/chat/web_mark.dart';

void main() {
  test('one name for content from outside: From a web page', () {
    expect(webMarkName, 'From a web page');
    expect(fromWebBadge, 'From a web page');
  });

  testWidgets('the mark reads From a web page, never Web', (tester) async {
    await tester.pumpWidget(
        const MaterialApp(home: Scaffold(body: Center(child: WebMark()))));
    expect(find.text('From a web page'), findsOneWidget);
    expect(find.text('Web'), findsNothing);
    expect(find.bySemanticsLabel('From a web page'), findsOneWidget);
  });
}
