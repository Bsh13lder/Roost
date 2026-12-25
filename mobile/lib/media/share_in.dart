import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/api_error.dart';
import '../api/models.dart';
import '../api/providers.dart';
import '../theme/tokens.dart';
import 'attachments.dart';
import 'file_ref.dart';
import 'file_source.dart';
import 'file_upload.dart';
import 'media_ref.dart';

/// The kinds Roost reads, by extension (the server's kinds; pictures in
/// [pictureExtensions]).
const _fileTypes = {'pdf', 'txt', 'md', 'csv', 'docx', 'xlsx'};

const shareSignIn = 'Sign in to Roost first, then share again.';
const shareUnreachable = "Couldn't reach your Mac. Try sharing again in a moment.";

bool isReadableName(String name) => isPictureName(name) || _fileTypes.contains(extensionOf(name));

/// A share sorted for sending: what goes, and the plain lines about what won't.
class SharePlan {
  SharePlan(List<PickedFile> shared)
      : pictures = [for (final f in shared) if (!f.tooBig && !f.failed && isReadableName(f.name) && isPictureName(f.name)) f],
        files = [for (final f in shared) if (!f.tooBig && !f.failed && isReadableName(f.name) && !isPictureName(f.name)) f],
        _unsupported = [for (final f in shared) if (!f.tooBig && !f.failed && !isReadableName(f.name)) f.name],
        _big = [for (final f in shared) if (f.tooBig && !f.failed) f.name],
        _failed = [for (final f in shared) if (f.failed) f.name];

  final List<PickedFile> pictures;
  final List<PickedFile> files;
  final List<String> _unsupported;
  final List<String> _big;
  final List<String> _failed;

  bool get hasFiles => pictures.isNotEmpty || files.isNotEmpty;

  List<String> get skippedLines => [
        if (_unsupported.isNotEmpty) "Skipped: ${_unsupported.join(', ')} (Roost can't read this kind of file yet).",
        ?bigLine(_big),
        ?failedLine(_failed),
      ];

  String? get tooMany => pictures.length > mediaMax
      ? 'Up to $mediaMax pictures at a time.'
      : files.length > filesMax
          ? 'Up to $filesMax files at a time.'
          : null;
}

/// Asks the phone for what another app shared, at start and whenever Roost
/// comes back to the front, and opens the share sheet over the current screen.
class ShareInHost extends ConsumerStatefulWidget {
  const ShareInHost({super.key, required this.child, required this.navigatorKey, required this.onOpenChat});

  final Widget child;
  final GlobalKey<NavigatorState> navigatorKey;
  final void Function(String botId) onOpenChat;

  @override
  ConsumerState<ShareInHost> createState() => _ShareInHostState();
}

class _ShareInHostState extends ConsumerState<ShareInHost> with WidgetsBindingObserver {
  late final FileSource _source = ref.read(fileSourceProvider);
  SharedIn? _waiting;
  bool _showing = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _ask();
      if (mounted) _source.onSharedArrived = _ask;
    });
  }

  @override
  void dispose() {
    _source.onSharedArrived = null;
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _ask();
  }

  Future<void> _ask() async {
    final got = await _source.shared();
    if (!mounted || got.isEmpty) return;
    _waiting = got;
    _tryShow();
  }

  /// Waits for the app to know if you are signed in, then shows the sheet.
  void _tryShow() {
    final shared = _waiting;
    final navigator = widget.navigatorKey.currentContext;
    final auth = ref.read(authProvider);
    if (shared == null || _showing || navigator == null || !auth.ready) return;
    _waiting = null;
    _showing = true;
    showModalBottomSheet<void>(
      context: navigator,
      isScrollControlled: true,
      backgroundColor: Tokens.panel,
      builder: (_) => UncontrolledProviderScope(
        container: ProviderScope.containerOf(context),
        child: auth.signedIn ? _ShareSheet(shared: shared, onOpenChat: widget.onOpenChat) : const _SignedOutSheet(),
      ),
    ).whenComplete(() {
      _showing = false;
      _tryShow();
    });
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(authProvider, (_, _) => _tryShow());
    return widget.child;
  }
}

class _SignedOutSheet extends StatelessWidget {
  const _SignedOutSheet();

  @override
  Widget build(BuildContext context) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(Tokens.space4),
          child: Row(children: [
            const Expanded(child: Text(shareSignIn, key: Key('share-signin'))),
            TextButton(onPressed: () => Navigator.pop(context), child: const Text('OK')),
          ]),
        ),
      );
}

class _ShareSheet extends ConsumerStatefulWidget {
  const _ShareSheet({required this.shared, required this.onOpenChat});

  final SharedIn shared;
  final void Function(String botId) onOpenChat;

  @override
  ConsumerState<_ShareSheet> createState() => _ShareSheetState();
}

class _ShareSheetState extends ConsumerState<_ShareSheet> {
  late final SharePlan _plan = SharePlan(widget.shared.files);
  late final TextEditingController _line = TextEditingController(text: widget.shared.text.trim());
  List<Bot>? _bots;
  String? _picked;
  String? _error;
  bool _busy = false;
  // What the server already took, so a retry doesn't send it twice.
  final _media = <int, MediaRef>{};
  final _taken = <int, FileRef>{};

  @override
  void initState() {
    super.initState();
    _loadBots();
  }

  @override
  void dispose() {
    _line.dispose();
    super.dispose();
  }

  Future<void> _loadBots() async {
    try {
      final data = await ref.read(apiClientProvider).get('/api/bots') as List;
      final bots = [for (final j in data) Bot.fromJson((j as Map).cast<String, dynamic>())];
      // The main bot first, and picked.
      final sorted = [...bots.where((b) => b.isPrimary), ...bots.where((b) => !b.isPrimary)];
      if (!mounted) return;
      setState(() {
        _bots = sorted;
        _picked = sorted.isEmpty ? null : sorted.first.id;
        if (sorted.isEmpty) _error = shareUnreachable;
      });
    } on ApiException {
      if (mounted) setState(() => _error = shareUnreachable);
    }
  }

  bool get _canSend => !_busy && _picked != null && (_plan.hasFiles || _line.text.trim().isNotEmpty);

  Future<void> _send() async {
    final botId = _picked;
    final tooMany = _plan.tooMany;
    if (botId == null) return;
    if (tooMany != null) return setState(() => _error = tooMany);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final api = ref.read(apiClientProvider);
      final chat = await api.post('/api/bots/${Uri.encodeComponent(botId)}/chat') as Map;
      final threadId = chat['id'] as String;
      await _uploadAll(threadId);
      final media = [for (var i = 0; i < _plan.pictures.length; i++) _media[i]!.id];
      final files = [for (var i = 0; i < _plan.files.length; i++) _taken[i]!.id];
      await api.post('/api/threads/${Uri.encodeComponent(threadId)}/messages', {
        'text': _line.text.trim(),
        if (media.isNotEmpty) 'media_ids': media,
        if (files.isNotEmpty) 'file_ids': files,
      });
      if (!mounted) return;
      Navigator.pop(context);
      widget.onOpenChat(botId);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _uploadAll(String threadId) async {
    final api = ref.read(apiClientProvider);
    for (var i = 0; i < _plan.pictures.length; i++) {
      _media[i] ??= await uploadPicture(api, threadId, _plan.pictures[i].bytes);
    }
    for (var i = 0; i < _plan.files.length; i++) {
      final f = _plan.files[i];
      _taken[i] ??= await uploadFile(api, threadId, f.name, f.bytes);
    }
  }

  @override
  Widget build(BuildContext context) {
    final bots = _bots;
    return SafeArea(
      child: Padding(
        padding: EdgeInsets.fromLTRB(
            Tokens.space4, Tokens.space3, Tokens.space4, Tokens.space3 + MediaQuery.of(context).viewInsets.bottom),
        child: SingleChildScrollView(
          child: Column(key: const Key('share-sheet'), mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            for (final f in [..._plan.pictures, ..._plan.files])
              Padding(
                padding: const EdgeInsets.only(bottom: Tokens.space1),
                child: Row(children: [
                  const Icon(Icons.description_outlined, size: 16, color: Tokens.textSecondary),
                  const SizedBox(width: Tokens.space1),
                  Flexible(child: Text(f.name, overflow: TextOverflow.ellipsis)),
                ]),
              ),
            for (final line in _plan.skippedLines)
              Padding(
                padding: const EdgeInsets.only(bottom: Tokens.space1),
                child: Text(line, style: const TextStyle(color: Tokens.textFaint, fontSize: Tokens.fsLabel)),
              ),
            const SizedBox(height: Tokens.space2),
            const Text('Send to', style: TextStyle(fontWeight: FontWeight.w600)),
            if (bots != null)
              RadioGroup<String>(
                groupValue: _picked,
                // Not while sending: the uploads already went to this bot's chat.
                onChanged: (v) => _busy ? null : setState(() {
                  // What the server took for one bot's chat is not for another's.
                  if (v != _picked) {
                    _media.clear();
                    _taken.clear();
                  }
                  _picked = v;
                }),
                child: Column(children: [
                  for (final b in bots)
                    RadioListTile<String>(
                        key: Key('share-bot-${b.id}'), value: b.id, title: Text(b.name), dense: true, enabled: !_busy),
                ]),
              )
            else if (_error == null)
              const Padding(padding: EdgeInsets.all(Tokens.space3), child: Center(child: CircularProgressIndicator())),
            if (bots != null) ...[
              TextField(
                key: const Key('share-line'),
                controller: _line,
                minLines: 1,
                maxLines: 4,
                onChanged: (_) => setState(() {}),
                decoration: const InputDecoration(hintText: 'Add a line (optional)'),
              ),
              const SizedBox(height: Tokens.space2),
              FilledButton(
                key: const Key('share-send'),
                onPressed: _canSend ? _send : null,
                child: Text(_busy ? 'Sending…' : 'Send'),
              ),
            ],
            if (_error != null)
              Padding(
                padding: const EdgeInsets.only(top: Tokens.space2),
                child: Text(_error!, style: const TextStyle(color: Tokens.dangerText, fontSize: Tokens.fsLabel)),
              ),
          ]),
        ),
      ),
    );
  }
}
