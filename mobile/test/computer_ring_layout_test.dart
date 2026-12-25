import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/computer/remote_view.dart';
import 'package:roost_mobile/computer/rfb_session.dart';

import 'fake_socket.dart';

// Owner, 2026-12-04 (Xiaomi 15): "when the bot is clicking on a page it
// disappears, and appears again". A finished click ring was an empty
// non-positioned box, so a loose Stack shrank to zero width and the screen's
// picture went with it until the next click.

Size _screenSize(WidgetTester tester) => tester.getSize(find
    .descendant(of: find.byType(RemoteView), matching: find.byType(CustomPaint))
    .first);

void main() {
  testWidgets('the screen keeps its full width after a click ring ends',
      (tester) async {
    final socket = FakeSocket();
    final session = RfbSession(socket, controlling: false);
    addTearDown(session.dispose);
    socket.handshake(); // the remote screen's size, so the ring has a place
    await tester.pump();
    Widget view(RingMark? ring) => MaterialApp(
          home: Scaffold(
            // Loose width, as on the Computer screen.
            body: Column(children: [
              Expanded(
                  child: RemoteView(
                      session: session, controlling: false, ring: ring)),
            ]),
          ),
        );

    await tester.pumpWidget(view(null));
    final full = _screenSize(tester).width;
    expect(full, greaterThan(0));

    await tester.pumpWidget(view(const RingMark(Offset(10, 10), 1)));
    await tester.pump(ringDuration ~/ 2);
    expect(_screenSize(tester).width, full); // while the ring shows
    await tester.pump(ringDuration);
    expect(_screenSize(tester).width, full); // and after it ends
  });
}
