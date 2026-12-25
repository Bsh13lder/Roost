import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/media/file_source.dart';
import 'package:roost_mobile/media/share_in.dart';

import '../fake_adapter.dart';

class _Files implements FileSource {
  _Files(this.incoming);
  SharedIn incoming;
  int asked = 0;
  VoidCallback? arrived;

  @override
  set onSharedArrived(VoidCallback? cb) => arrived = cb;

  @override
  Future<SharedIn> shared() async {
    asked += 1;
    final now = incoming;
    incoming = SharedIn.empty;
    return now;
  }

  @override
  Future<List<PickedFile>> pick() async => const [];
  @override
  Future<void> open(String name, Uint8List bytes) async {}
  @override
  Future<void> share(String name, Uint8List bytes) async {}
}

PickedFile _f(String name) => PickedFile(name, Uint8List.fromList([1, 2, 3]));

FakeAdapter _server(List<String> log, {bool botsDown = false, int? uploadFails, String? failOn}) {
  var n = 0;
  return FakeAdapter((o) {
    if (o.path == '/api/bots') {
      if (botsDown) return FakeAdapter.json({'detail': 'down'}, status: 502);
      return FakeAdapter.json([
        {'id': 'b2', 'name': 'Scout', 'avatar': {}, 'status': 'idle'},
        {'id': 'b1', 'name': 'Gela', 'avatar': {}, 'status': 'idle', 'is_primary': true},
      ]);
    }
    final chat = RegExp(r'^/api/bots/(\w+)/chat$').firstMatch(o.path);
    if (chat != null) return FakeAdapter.json({'id': 't-${chat.group(1)}', 'bot_id': chat.group(1)});
    final up = RegExp(r'^/api/threads/([\w-]+)/(files|media)$').firstMatch(o.path);
    if (up != null) {
      final form = o.data as FormData;
      log.add('${up.group(2)} ${up.group(1)} ${form.files.first.value.filename}');
      if (failOn == '${up.group(1)} ${form.files.first.value.filename}') {
        return FakeAdapter.json({'detail': 'That file is bigger than 25 MB.'}, status: 413);
      }
      if (uploadFails != null) return FakeAdapter.json({'detail': 'That file is bigger than 25 MB.'}, status: uploadFails);
      n += 1;
      return up.group(2) == 'files'
          ? FakeAdapter.json({'id': 'f$n', 'name': 'x', 'kind': 'pdf', 'size': 3, 'source': 'user'})
          : FakeAdapter.json({'id': 'm$n', 'width': 4, 'height': 4});
    }
    if (o.path.endsWith('/messages') && o.method == 'POST') {
      log.add('send ${o.path} ${o.data}');
      return FakeAdapter.json({'message_id': 'x9', 'status': 'started'});
    }
    return FakeAdapter.json({});
  });
}

Future<List<String>> _open(WidgetTester tester, SharedIn incoming,
    {FakeAdapter? adapter, bool signedIn = true, List<String>? log, _Files? files, List<String>? opened}) async {
  final lines = log ?? <String>[];
  final key = GlobalKey<NavigatorState>();
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(MemorySessionStore()..token = signedIn ? 'tok' : null),
    httpAdapterProvider.overrideWithValue(adapter ?? _server(lines)),
    fileSourceProvider.overrideWithValue(files ?? _Files(incoming)),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: MaterialApp(
      navigatorKey: key,
      home: const Scaffold(body: Text('home')),
      builder: (context, child) => ShareInHost(
        navigatorKey: key,
        onOpenChat: (id) => (opened ?? <String>[]).add(id),
        child: child!,
      ),
    ),
  ));
  await tester.pumpAndSettle();
  return lines;
}

/// Holds every upload until [gate] completes, so a test can look at the sheet mid-send.
class _SlowAdapter extends FakeAdapter {
  _SlowAdapter(super.handler);
  final gate = Completer<void>();

  @override
  Future<ResponseBody> fetch(RequestOptions options, Stream<List<int>>? requestStream, Future<void>? cancelFuture) async {
    if (options.path.endsWith('/files')) await gate.future;
    return super.fetch(options, requestStream, cancelFuture);
  }
}

void main() {
  testWidgets('the bot can\'t be changed while the share is sending', (tester) async {
    final log = <String>[];
    final slow = _SlowAdapter(_server(log).handler);
    await _open(tester, SharedIn([_f('contract.pdf')]), adapter: slow, log: log);
    await tester.tap(find.byKey(const Key('share-send')));
    await tester.pump();
    final tile = tester.widget<RadioListTile<String>>(find.byKey(const Key('share-bot-b2')));
    expect(tile.enabled, isFalse);
    await tester.tap(find.byKey(const Key('share-bot-b2')), warnIfMissed: false);
    await tester.pump();
    expect(tester.widget<RadioGroup<String>>(find.byType(RadioGroup<String>)).groupValue, 'b1');
    slow.gate.complete();
    await tester.pumpAndSettle();
    expect(log.first, 'files t-b1 contract.pdf');
  });

  testWidgets('nothing shared opens no sheet', (tester) async {
    await _open(tester, SharedIn.empty);
    expect(find.byKey(const Key('share-sheet')), findsNothing);
  });

  testWidgets('a shared PDF opens the sheet with the main bot first and picked', (tester) async {
    await _open(tester, SharedIn([_f('contract.pdf')]));
    expect(find.byKey(const Key('share-sheet')), findsOneWidget);
    expect(find.text('Send to'), findsOneWidget);
    expect(find.text('contract.pdf'), findsOneWidget);
    final first = tester.getTopLeft(find.byKey(const Key('share-bot-b1'))).dy;
    final second = tester.getTopLeft(find.byKey(const Key('share-bot-b2'))).dy;
    expect(first, lessThan(second));
    expect(tester.widget<RadioGroup<String>>(find.byType(RadioGroup<String>)).groupValue, 'b1');
  });

  testWidgets('Send uploads to the bot\'s chat, sends the message and opens that chat', (tester) async {
    final opened = <String>[];
    final log = await _open(tester, SharedIn([_f('contract.pdf')]), opened: opened);
    await tester.enterText(find.byKey(const Key('share-line')), 'For the lawyer');
    await tester.tap(find.byKey(const Key('share-send')));
    await tester.pumpAndSettle();
    expect(log, ['files t-b1 contract.pdf', 'send /api/threads/t-b1/messages {text: For the lawyer, file_ids: [f1]}']);
    expect(opened, ['b1']);
    expect(find.byKey(const Key('share-sheet')), findsNothing);
  });

  testWidgets('another bot can be picked', (tester) async {
    final opened = <String>[];
    final log = await _open(tester, SharedIn([_f('a.txt')]), opened: opened);
    await tester.tap(find.byKey(const Key('share-bot-b2')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('share-send')));
    await tester.pumpAndSettle();
    expect(log.first, 'files t-b2 a.txt');
    expect(opened, ['b2']);
  });

  testWidgets('a .zip is skipped and said, the PDF still goes', (tester) async {
    final log = await _open(tester, SharedIn([_f('contract.pdf'), _f('archive.zip')]));
    expect(find.text("Skipped: archive.zip (Roost can't read this kind of file yet)."), findsOneWidget);
    await tester.tap(find.byKey(const Key('share-send')));
    await tester.pumpAndSettle();
    expect(log.where((l) => l.startsWith('files')), ['files t-b1 contract.pdf']);
  });

  testWidgets('several skipped names join with a comma', (tester) async {
    await _open(tester, SharedIn([_f('a.zip'), _f('b.exe')]));
    expect(find.text("Skipped: a.zip, b.exe (Roost can't read this kind of file yet)."), findsOneWidget);
    expect(tester.widget<FilledButton>(find.byKey(const Key('share-send'))).onPressed, isNull);
  });

  testWidgets('a picture goes through the picture path', (tester) async {
    final log = await _open(tester, SharedIn([_f('photo.jpg'), _f('notes.md')]));
    await tester.tap(find.byKey(const Key('share-send')));
    await tester.pumpAndSettle();
    expect(log[0], 'media t-b1 picture.jpg');
    expect(log[1], 'files t-b1 notes.md');
    expect(log[2], contains('media_ids: [m1]'));
    expect(log[2], contains('file_ids: [f2]'));
  });

  testWidgets('shared text with no file fills the line and sends as words', (tester) async {
    final log = await _open(tester, const SharedIn([], text: 'https://example.com/x'));
    expect(find.byKey(const Key('share-sheet')), findsOneWidget);
    expect(tester.widget<TextField>(find.byKey(const Key('share-line'))).controller!.text, 'https://example.com/x');
    await tester.tap(find.byKey(const Key('share-send')));
    await tester.pumpAndSettle();
    expect(log.single, 'send /api/threads/t-b1/messages {text: https://example.com/x}');
  });

  testWidgets('a failed upload says why and sends no message', (tester) async {
    final log = await _open(tester, SharedIn([_f('a.pdf')]), adapter: _server([], uploadFails: 413));
    await tester.tap(find.byKey(const Key('share-send')));
    await tester.pumpAndSettle();
    expect(find.text('That file is bigger than 25 MB.'), findsOneWidget);
    expect(find.byKey(const Key('share-sheet')), findsOneWidget);
    expect(log.where((l) => l.startsWith('send')), isEmpty);
  });

  testWidgets('a Mac that cannot be reached says so in plain words', (tester) async {
    await _open(tester, SharedIn([_f('a.pdf')]), adapter: _server([], botsDown: true));
    expect(find.text("Couldn't reach your Mac. Try sharing again in a moment."), findsOneWidget);
    expect(find.byKey(const Key('share-send')), findsNothing);
  });

  testWidgets('signed out says to sign in and keeps nothing', (tester) async {
    final files = _Files(SharedIn([_f('a.pdf')]));
    await _open(tester, SharedIn.empty, signedIn: false, files: files);
    expect(find.text('Sign in to Roost first, then share again.'), findsOneWidget);
    expect(find.byKey(const Key('share-send')), findsNothing);
    expect(files.incoming.isEmpty, isTrue);
  });


  testWidgets('a file the phone could not read is skipped and said, the rest goes', (tester) async {
    final log = await _open(tester, SharedIn([_f('a.pdf'), PickedFile('bad.pdf', Uint8List(0), failed: true), _f('z.zip')]));
    expect(find.text("Skipped: z.zip (Roost can't read this kind of file yet). Couldn't read bad.pdf."), findsNothing);
    expect(find.text("Skipped: z.zip (Roost can't read this kind of file yet)."), findsOneWidget);
    expect(find.text("Couldn't read bad.pdf."), findsOneWidget);
    await tester.tap(find.byKey(const Key('share-send')));
    await tester.pumpAndSettle();
    expect(log.where((l) => l.startsWith('files')), ['files t-b1 a.pdf']);
  });

  testWidgets('switching bots after a failed upload sends everything to the new bot', (tester) async {
    final log = <String>[];
    await _open(tester, SharedIn([_f('a.pdf'), _f('b.pdf')]), log: log, adapter: _server(log, failOn: 't-b1 b.pdf'));
    await tester.tap(find.byKey(const Key('share-send')));
    await tester.pumpAndSettle();
    expect(find.text('That file is bigger than 25 MB.'), findsOneWidget);
    await tester.tap(find.byKey(const Key('share-bot-b2')));
    await tester.pumpAndSettle();
    log.clear();
    await tester.tap(find.byKey(const Key('share-send')));
    await tester.pumpAndSettle();
    expect(log, ['files t-b2 a.pdf', 'files t-b2 b.pdf', 'send /api/threads/t-b2/messages {text: , file_ids: [f2, f3]}']);
  });

  testWidgets('a share that arrives while Roost is in front opens the sheet at once', (tester) async {
    final files = _Files(SharedIn.empty);
    await _open(tester, SharedIn.empty, files: files);
    expect(find.byKey(const Key('share-sheet')), findsNothing);
    files.incoming = SharedIn([_f('a.pdf')]);
    files.arrived!();
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('share-sheet')), findsOneWidget);
  });

  group('PhoneFileSource.shared', () {
    const channel = MethodChannel(filesChannelName);
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    tearDown(() => messenger.setMockMethodCallHandler(channel, null));

    test('decodes files and text', () async {
      messenger.setMockMethodCallHandler(channel, (call) async {
        expect(call.method, 'shared');
        return {
          'files': [
            {'name': 'a.pdf', 'bytes': Uint8List.fromList([1])},
            {'name': 'big.pdf', 'tooBig': true},
          ],
          'text': 'hi',
        };
      });
      final got = await PhoneFileSource().shared();
      expect(got.files.map((f) => f.name), ['a.pdf', 'big.pdf']);
      expect(got.files.last.tooBig, isTrue);
      expect(got.text, 'hi');
    });

    test('a file marked failed is kept as failed', () async {
      messenger.setMockMethodCallHandler(channel, (call) async => {
            'files': [
              {'name': 'x.pdf', 'failed': true},
            ],
            'text': '',
          });
      final got = await PhoneFileSource().shared();
      expect(got.files.single.failed, isTrue);
    });

    test('sharedArrived from the phone calls the listener', () async {
      final source = PhoneFileSource();
      var n = 0;
      source.onSharedArrived = () => n += 1;
      await messenger.handlePlatformMessage(
          filesChannelName, const StandardMethodCodec().encodeMethodCall(const MethodCall('sharedArrived')), (_) {});
      expect(n, 1);
      source.onSharedArrived = null;
    });

    test('nothing, or a channel error, is empty', () async {
      messenger.setMockMethodCallHandler(channel, (call) async => null);
      expect((await PhoneFileSource().shared()).isEmpty, isTrue);
      messenger.setMockMethodCallHandler(channel, (call) async => throw PlatformException(code: 'x'));
      expect((await PhoneFileSource().shared()).isEmpty, isTrue);
    });
  });

  test('which kinds Roost reads', () {
    expect(isReadableName('A.PDF'), isTrue);
    expect(isReadableName('x.docx'), isTrue);
    expect(isReadableName('x.webp'), isTrue);
    expect(isReadableName('archive.zip'), isFalse);
    expect(isReadableName('noextension'), isFalse);
  });
}
