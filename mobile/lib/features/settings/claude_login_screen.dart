import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/providers.dart';
import '../../platform/link_opener.dart';
import '../../theme/tokens.dart';
import '../../widgets/grouped_card.dart';
import '../../widgets/profile_kit.dart';

/// Settings → Claude (owner, 2026-11-12): Roost's own Claude login, renewed
/// from the phone. Log in to Claude has the Mac start `claude auth login`
/// (`POST /api/claude-login/start`) and opens its sign-in link here; the code
/// Claude shows after signing in is pasted back (`POST /api/claude-login/code`).

const claudeLoginPath = '/claude-login';
const _claudeHosts = {'claude.com', 'claude.ai', 'platform.claude.com'};
const _steps =
    '1. Tap Log in to Claude and sign in with your Claude account.\n'
    '2. Claude shows a code. Copy it.\n'
    '3. Come back here, paste it and tap Finish.';
const _notClaudeText = "The Mac sent a link that isn't a Claude link, so Roost didn't open it.";
const _noBrowserText = "The phone couldn't open the link. It's copied: paste it in your browser.";

@immutable
class ClaudeLoginStatus {
  const ClaudeLoginStatus({required this.status, required this.loggedIn});

  factory ClaudeLoginStatus.fromJson(Map<String, dynamic> j) =>
      ClaudeLoginStatus(status: '${j['status'] ?? ''}', loggedIn: j['logged_in'] == true);

  final String status;
  final bool loggedIn;
}

/// "Logged in until …", "Expired: log in again" or "Not logged in".
String claudeStatusLabel(ClaudeLoginStatus s) {
  if (s.loggedIn) return 'L${s.status.substring(1)}';
  return s.status == 'expired' ? 'Expired: log in again' : 'Not logged in';
}

/// An https link on one of Claude's own hosts.
bool isClaudeLink(String url) {
  final uri = Uri.tryParse(url);
  return uri != null && uri.scheme == 'https' && _claudeHosts.contains(uri.host);
}

final claudeLoginProvider = FutureProvider.autoDispose<ClaudeLoginStatus>((ref) async {
  final data = await ref.watch(apiClientProvider).get('/api/claude-login');
  return ClaudeLoginStatus.fromJson((data as Map).cast<String, dynamic>());
});

/// The Settings row: "Claude · Logged in until …", red while it can't think.
class ClaudeLoginRow extends ConsumerWidget {
  const ClaudeLoginRow({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final status = ref.watch(claudeLoginProvider).valueOrNull;
    return GroupedCard(label: 'Roost', children: [
      NavRow(
        key: const Key('settings-claude-login'),
        icon: Icons.auto_awesome_outlined,
        label: 'Claude',
        value: status == null ? '' : claudeStatusLabel(status),
        danger: status != null && !status.loggedIn,
        onTap: () => context.push(claudeLoginPath),
      ),
    ]);
  }
}

class ClaudeLoginScreen extends ConsumerStatefulWidget {
  const ClaudeLoginScreen({super.key});

  @override
  ConsumerState<ClaudeLoginScreen> createState() => _ClaudeLoginScreenState();
}

class _ClaudeLoginScreenState extends ConsumerState<ClaudeLoginScreen> {
  final _code = TextEditingController();
  bool _started = false, _busy = false;
  String? _message;
  bool _bad = false;

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  void _say(String? text, {bool bad = false}) => setState(() {
        _message = text;
        _bad = bad;
      });

  Future<void> _run(Future<void> Function() work) async {
    setState(() => _busy = true);
    try {
      await work();
    } catch (e) {
      _say(describe(e), bad: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _start() => _run(() async {
        final data = await ref.read(apiClientProvider).post('/api/claude-login/start');
        final url = data is Map ? '${data['url'] ?? ''}' : '';
        if (!isClaudeLink(url)) return _say(_notClaudeText, bad: true);
        setState(() => _started = true);
        if (await ref.read(linkOpenerProvider).open(url)) return _say(null);
        await Clipboard.setData(ClipboardData(text: url));
        _say(_noBrowserText);
      });

  Future<void> _finish() => _run(() async {
        final code = _code.text.trim();
        if (code.isEmpty) return _say('Paste the code Claude showed you first.', bad: true);
        final data = await ref.read(apiClientProvider).post('/api/claude-login/code', {'code': code});
        final status = ClaudeLoginStatus.fromJson((data as Map).cast<String, dynamic>());
        _code.clear();
        setState(() => _started = false);
        ref.invalidate(claudeLoginProvider);
        _say('Done. ${claudeStatusLabel(status)}. Your bots can think again.');
      });

  @override
  Widget build(BuildContext context) {
    final status = ref.watch(claudeLoginProvider);
    return Scaffold(
      appBar: AppBar(backgroundColor: Tokens.bg, title: const Text('Claude')),
      body: ListView(padding: const EdgeInsets.all(Tokens.space4), children: [
        status.when(
          data: (s) => Quiet(claudeStatusLabel(s), bad: !s.loggedIn),
          error: (e, _) => Quiet(describe(e), bad: true),
          loading: () => const LinearProgressIndicator(),
        ),
        const SizedBox(height: Tokens.space3),
        const Quiet('Your bots think with your Claude subscription. When its login '
            'expires they stop until you log in again.'),
        const SizedBox(height: Tokens.space4),
        const Text(_steps),
        const SizedBox(height: Tokens.space4),
        FilledButton(
          key: const Key('claude-login-start'),
          onPressed: _busy ? null : _start,
          child: Text(_started ? 'Open the sign-in again' : 'Log in to Claude'),
        ),
        if (_started) ..._codeField(),
        if (_message != null) ...[
          const SizedBox(height: Tokens.space3),
          Quiet(_message!, bad: _bad),
        ],
      ]),
    );
  }

  List<Widget> _codeField() => [
        const SizedBox(height: Tokens.space4),
        TextField(
          key: const Key('claude-login-code'),
          controller: _code,
          autocorrect: false,
          enableSuggestions: false,
          decoration: const InputDecoration(labelText: 'Code from Claude'),
        ),
        const SizedBox(height: Tokens.space3),
        FilledButton.tonal(
          key: const Key('claude-login-finish'),
          onPressed: _busy ? null : _finish,
          child: const Text('Finish'),
        ),
      ];
}
