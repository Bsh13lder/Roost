import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/features/chat/chat_screen.dart';
import 'package:roost_mobile/media/file_ref.dart';
import 'package:roost_mobile/media/file_source.dart';

import '../fake_adapter.dart';

// A tiny PNG's first bytes: enough for the picture upload's type.
final _png = Uint8List.fromList([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

class _FakeFiles implements FileSource {
  _FakeFiles([List<PickedFile>? picks])
      : picks = picks ??
            [
              PickedFile('contract.pdf', Uint8List.fromList([1, 2, 3])),
              PickedFile('notes.txt', Uint8List.fromList([4, 5])),
            ];
  final List<PickedFile> picks;
  final opened = <String>[];
  final sharedOut = <String>[];

  @override
  Future<List<PickedFile>> pick() async => picks;

  @override
  set onSharedArrived(VoidCallback? cb) {}

  @override
  Future<SharedIn> shared() async => SharedIn.empty;

  @override
  Future<void> open(String name, Uint8List bytes) async => opened.add('$name:${bytes.length}');

  @override
  Future<void> share(String name, Uint8List bytes) async => sharedOut.add('$name:${bytes.length}');
}

FakeAdapter _server(List<String> log, {int? failWith, List<Object> messages = const []}) {
  var n = 0;
  return FakeAdapter((o) {
    if (o.path == '/api/bots/b1/chat') return FakeAdapter.json({'id': 't1', 'bot_id': 'b1'});
    if (o.path == '/api/bots/b1') return FakeAdapter.json({'id': 'b1', 'name': 'Gela', 'computer': 'linux'});
    if (o.path == '/api/threads/t1/messages' && o.method == 'GET') return FakeAdapter.json(messages);
    if (o.path == '/api/threads/t1/files') {
      n += 1;
      final form = o.data as FormData;
      log.add('file ${form.files.first.value.filename}');
      if (failWith != null) {
        return FakeAdapter.json({'detail': 'That file is bigger than 25 MB.'}, status: failWith);
      }
      return FakeAdapter.json({'id': 'f$n', 'name': 'x', 'kind': 'pdf', 'size': 3, 'source': 'user'});
    }
    if (o.path == '/api/threads/t1/media') {
      log.add('media');
      return FakeAdapter.json({'id': 'p1', 'width': 4, 'height': 4});
    }
    if (o.path == '/api/files/f9') {
      log.add('get f9');
      return FakeAdapter.json({});
    }
    if (o.path == '/api/threads/t1/messages' && o.method == 'POST') {
      log.add('send ${o.data}');
      return FakeAdapter.json({'message_id': 'm9', 'status': 'started'});
    }
    return FakeAdapter.json({});
  });
}

Future<void> _open(WidgetTester tester, FakeAdapter adapter, _FakeFiles files) async {
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(MemorySessionStore()),
    httpAdapterProvider.overrideWithValue(adapter),
    fileSourceProvider.overrideWithValue(files),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: const MaterialApp(home: ChatScreen(botId: 'b1')),
  ));
  await tester.pumpAndSettle();
}

Future<void> _pickFiles(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('composer-plus')));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key('attach-file')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('a picked picture goes the picture way, the PDF as a file', (tester) async {
    final log = <String>[];
    await _open(tester, _server(log), _FakeFiles([PickedFile('cat.png', _png), PickedFile('contract.pdf', Uint8List(3))]));
    await _pickFiles(tester);
    expect(find.byKey(const Key('tray-item')), findsOneWidget);
    expect(find.byKey(const Key('tray-file')), findsOneWidget);
    expect(find.text('cat.png'), findsNothing);
    await tester.tap(find.byKey(const Key('send')));
    await tester.pumpAndSettle();
    expect(log, ['media', 'file contract.pdf', 'send {text: , media_ids: [p1], file_ids: [f1]}']);
  });

  testWidgets('one file too big is skipped and named; the rest stay', (tester) async {
    await _open(tester, _server([]),
        _FakeFiles([PickedFile('big.pdf', Uint8List(0), tooBig: true), PickedFile('notes.txt', Uint8List(2))]));
    await _pickFiles(tester);
    expect(find.byKey(const Key('tray-file')), findsOneWidget);
    expect(find.text('notes.txt'), findsOneWidget);
    expect(find.text('Skipped: big.pdf (bigger than 25 MB).'), findsOneWidget);
  });

  testWidgets('a file the phone could not read is named; the rest stay', (tester) async {
    await _open(tester, _server([]),
        _FakeFiles([PickedFile('odd.pdf', Uint8List(0), failed: true), PickedFile('notes.txt', Uint8List(2))]));
    await _pickFiles(tester);
    expect(find.byKey(const Key('tray-file')), findsOneWidget);
    expect(find.text("Couldn't read odd.pdf."), findsOneWidget);
  });

  testWidgets('the File row no longer offers pictures as files', (tester) async {
    await _open(tester, _server([]), _FakeFiles());
    await tester.tap(find.byKey(const Key('composer-plus')));
    await tester.pumpAndSettle();
    expect(find.text('A PDF, Word, Excel or text file for the bot to read'), findsOneWidget);
  });

  testWidgets('picking two files puts two chips in the tray', (tester) async {
    await _open(tester, _server([]), _FakeFiles());
    await _pickFiles(tester);
    expect(find.byKey(const Key('tray-file')), findsNWidgets(2));
    expect(find.text('contract.pdf'), findsOneWidget);
    await tester.tap(find.byKey(const Key('tray-file-remove')).first);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('tray-file')), findsOneWidget);
  });

  testWidgets('Send posts each file, then the message with both file_ids', (tester) async {
    final log = <String>[];
    await _open(tester, _server(log), _FakeFiles());
    await _pickFiles(tester);
    await tester.tap(find.byKey(const Key('send')));
    await tester.pumpAndSettle();
    expect(log, ['file contract.pdf', 'file notes.txt', 'send {text: , file_ids: [f1, f2]}']);
    expect(find.byKey(const Key('tray-file')), findsNothing);
  });

  testWidgets('a 413 says the file is too big and keeps the chips', (tester) async {
    final log = <String>[];
    await _open(tester, _server(log, failWith: 413), _FakeFiles());
    await _pickFiles(tester);
    await tester.tap(find.byKey(const Key('send')));
    await tester.pumpAndSettle();
    expect(find.text('That file is bigger than 25 MB.'), findsOneWidget);
    expect(find.byKey(const Key('tray-file')), findsNWidgets(2));
    expect(log.where((l) => l.startsWith('send')), isEmpty);
  });

  testWidgets('a message with files shows chips with name and size; a tap opens it', (tester) async {
    final log = <String>[];
    final files = _FakeFiles();
    final msgs = [
      {
        'id': 'm1', 'thread_id': 't1', 'role': 'user', 'body': 'See this', 'seq': 1,
        'created_at': '2026-12-17T10:00:00Z', 'kind': 'text',
        'files': [
          {'id': 'f9', 'name': 'contract.pdf', 'kind': 'pdf', 'size': 2048, 'source': 'user'},
        ],
      }
    ];
    await _open(tester, _server(log, messages: msgs), files);
    expect(find.text('contract.pdf'), findsOneWidget);
    expect(find.text('2 KB'), findsOneWidget);
    await tester.tap(find.byKey(const Key('file-f9')));
    await tester.pumpAndSettle();
    expect(log, contains('get f9'));
    expect(files.opened, hasLength(1));
    expect(files.opened.single, startsWith('contract.pdf:'));
  });

  testWidgets('a fetched file of any kind is shared, never opened in the viewer', (tester) async {
    final log = <String>[];
    final files = _FakeFiles();
    final msgs = [
      {
        'id': 'm2', 'thread_id': 't1', 'role': 'bot', 'body': "Here's the file from example.com.", 'seq': 2,
        'created_at': '2026-12-19T10:00:00Z', 'kind': 'text',
        'files': [
          {'id': 'f9', 'name': 'photos.zip', 'kind': 'other', 'size': 5000, 'source': 'bot'},
        ],
      }
    ];
    await _open(tester, _server(log, messages: msgs), files);
    expect(find.text('photos.zip'), findsOneWidget);
    await tester.tap(find.byKey(const Key('file-f9')));
    await tester.pumpAndSettle();
    expect(log, contains('get f9'));
    expect(files.opened, isEmpty);
    expect(files.sharedOut.single, startsWith('photos.zip:'));
  });

  test('sizes read in plain words', () {
    expect(fileSizeLabel(500), '500 B');
    expect(fileSizeLabel(2048), '2 KB');
    expect(fileSizeLabel(1572864), '1.5 MB');
  });

  group('PhoneFileSource', () {
    const channel = MethodChannel(filesChannelName);
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    tearDown(() => messenger.setMockMethodCallHandler(channel, null));

    test('pick decodes names, bytes and too-big marks', () async {
      messenger.setMockMethodCallHandler(channel, (call) async => [
            {'name': 'a.pdf', 'bytes': Uint8List.fromList([1, 2])},
            {'name': 'big.pdf', 'tooBig': true},
          ]);
      final got = await PhoneFileSource().pick();
      expect(got.map((f) => f.name), ['a.pdf', 'big.pdf']);
      expect(got.first.bytes, [1, 2]);
      expect(got.last.tooBig, isTrue);
    });

    test('an open that fails says it in plain words', () async {
      messenger.setMockMethodCallHandler(channel, (call) async {
        throw PlatformException(code: 'open-failed', message: "Couldn't open this file.");
      });
      expect(() => PhoneFileSource().open('x', Uint8List(1)),
          throwsA(isA<FileProblem>().having((e) => e.message, 'message', "Couldn't open this file.")));
    });
  });
}
