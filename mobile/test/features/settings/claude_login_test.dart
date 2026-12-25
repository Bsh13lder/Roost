import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/features/settings/claude_login_screen.dart';
import 'package:roost_mobile/platform/link_opener.dart';

import '../../fake_adapter.dart';

// Settings → Claude (owner, 2026-11-12: "add a login button, I'll log in with
// my phone, I don't have the computer here"): Log in to Claude opens Claude's
// sign-in link, the code Claude shows is pasted back, and the row says
// whether Roost is logged in.
const _link = 'https://claude.com/cai/oauth/authorize?code=true&state=s';
const _expired = {'status': 'expired', 'logged_in': false, 'pending': false};
const _done = {
  'status': 'logged in until 2027-11-12 10:00 UTC',
  'logged_in': true,
  'pending': false,
};

class _Opener implements LinkOpener {
  final opened = <String>[];

  @override
  Future<bool> open(String url) async {
    opened.add(url);
    return true;
  }
}

Future<(FakeAdapter, _Opener)> _pump(WidgetTester tester, FakeHandler handler,
    {Widget home = const ClaudeLoginScreen()}) async {
  final adapter = FakeAdapter(handler);
  final opener = _Opener();
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(MemorySessionStore()),
    httpAdapterProvider.overrideWithValue(adapter),
    linkOpenerProvider.overrideWithValue(opener),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: MaterialApp(home: Scaffold(body: home)),
  ));
  await tester.pumpAndSettle();
  return (adapter, opener);
}

FakeHandler _server({Object? codeReply, int codeStatus = 200, String link = _link}) {
  var loggedIn = false;
  return (o) {
    if (o.method == 'POST' && o.path == '/api/claude-login/start') {
      return FakeAdapter.json({'url': link});
    }
    if (o.method == 'POST' && o.path == '/api/claude-login/code') {
      if (codeStatus == 200) loggedIn = true;
      return FakeAdapter.json(codeReply ?? _done, status: codeStatus);
    }
    return FakeAdapter.json(loggedIn ? _done : _expired);
  };
}

void main() {
  test('the status reads the server words', () {
    expect(ClaudeLoginStatus.fromJson(_done).loggedIn, isTrue);
    expect(claudeStatusLabel(ClaudeLoginStatus.fromJson(_done)), 'Logged in until 2027-11-12 10:00 UTC');
    expect(claudeStatusLabel(ClaudeLoginStatus.fromJson(_expired)), 'Expired: log in again');
    expect(
        claudeStatusLabel(ClaudeLoginStatus.fromJson(
            {'status': 'not logged in', 'logged_in': false, 'pending': false})),
        'Not logged in');
  });

  test('only a Claude https link is opened', () {
    expect(isClaudeLink(_link), isTrue);
    expect(isClaudeLink('https://claude.ai/x'), isTrue);
    expect(isClaudeLink('http://claude.com/x'), isFalse);
    expect(isClaudeLink('https://evil.example/claude.com'), isFalse);
    expect(isClaudeLink('https://claude.com.evil.example/'), isFalse);
  });

  testWidgets('the Settings row says the login expired', (tester) async {
    await _pump(tester, _server(), home: const ClaudeLoginRow());
    expect(find.text('Claude'), findsOneWidget);
    expect(find.text('Expired: log in again'), findsOneWidget);
  });

  testWidgets('Log in to Claude opens the link, and the pasted code logs in',
      (tester) async {
    final (adapter, opener) = await _pump(tester, _server());
    expect(find.textContaining('Expired'), findsOneWidget);

    await tester.tap(find.byKey(const Key('claude-login-start')));
    await tester.pumpAndSettle();
    expect(opener.opened, [_link]);

    await tester.enterText(find.byKey(const Key('claude-login-code')), '  the-code#123 ');
    await tester.tap(find.byKey(const Key('claude-login-finish')));
    await tester.pumpAndSettle();

    final sent = adapter.requests.where((r) => r.path == '/api/claude-login/code').single;
    expect(sent.data, {'code': 'the-code#123'});
    expect(find.textContaining('Logged in until 2027-11-12'), findsWidgets);
  });

  testWidgets('a code that does not work shows the server words', (tester) async {
    await _pump(
        tester,
        _server(
            codeStatus: 400,
            codeReply: {'detail': "That code didn't work. Start again and paste the whole code."}));
    await tester.tap(find.byKey(const Key('claude-login-start')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('claude-login-code')), 'wrong');
    await tester.tap(find.byKey(const Key('claude-login-finish')));
    await tester.pumpAndSettle();
    expect(find.textContaining("That code didn't work"), findsOneWidget);
  });

  testWidgets('a link that is not Claude is never opened', (tester) async {
    final (_, opener) = await _pump(tester, _server(link: 'https://evil.example/x'));
    await tester.tap(find.byKey(const Key('claude-login-start')));
    await tester.pumpAndSettle();
    expect(opener.opened, isEmpty);
    expect(find.textContaining("isn't a Claude link"), findsOneWidget);
  });
}
