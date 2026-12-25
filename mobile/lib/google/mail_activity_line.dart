import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/api_error.dart';
import '../api/models.dart';
import '../chat/cards/card_base.dart';
import 'google_api.dart';
import 'package:flutter/material.dart';

const _fallback = 'Changed some emails';
const _done = {
  'archive': 'Archived {n}',
  'label': 'Labelled {n}',
  'mark_read': 'Marked {n} read',
  'mark_unread': 'Marked {n} unread',
  'trash': 'Moved {n} to the trash',
};

Map<String, dynamic>? _data(String body) {
  try {
    final d = jsonDecode(body);
    return d is Map<String, dynamic> ? d : null;
  } catch (_) {
    return null;
  }
}

String _emails(int n) => n == 1 ? '1 email' : '$n emails';
String _words(String action, int n) =>
    _done[action]?.replaceFirst('{n}', _emails(n)) ?? _fallback;

/// The same words as roost/google/mail_activity.py: "Archived 12 emails · Work".
String mailActivityText(String body) {
  final d = _data(body);
  final action = d?['action'];
  final count = d?['count'];
  final account = d?['account'];
  if (action is! String || count is! num || account is! String) {
    return _fallback;
  }
  final who = account.split(RegExp(r'\s+')).where((p) => p.isNotEmpty).join(' ');
  final n = count.toInt();
  if (action == 'undo') return 'Undid: ${_words('${d?['undid'] ?? ''}', n)} · $who';
  return '${_words(action, n)} · $who';
}

/// A Gmail change as one quiet line, with Undo while it can be undone (like the Mac's).
class MailActivityLine extends ConsumerStatefulWidget {
  const MailActivityLine({super.key, required this.message});
  final Message message;

  @override
  ConsumerState<MailActivityLine> createState() => _MailActivityState();
}

class _MailActivityState extends ConsumerState<MailActivityLine> {
  bool _spent = false;
  bool _busy = false;
  String? _error;

  Future<void> _undo() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    var spent = false;
    String? error;
    try {
      await ref.read(googleRepoProvider).undoMail(widget.message.id);
      spent = true;
    } on ApiException catch (e) {
      error = e.message;
      spent = e.status == 409; // nothing left to undo; any other failure can be tried again
    } catch (e) {
      debugPrint('Roost could not undo a mail change: $e');
      error = 'Something went wrong. Try again.';
    }
    if (mounted) {
      setState(() {
        _spent = spent;
        _error = error;
        _busy = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _data(widget.message.body);
    final canUndo = d != null && d['undo'] is Map && d['action'] != 'undo' && !_spent;
    return Column(children: [
      QuietLine(mailActivityText(widget.message.body),
          trailing: canUndo
              ? TextButton(onPressed: _busy ? null : _undo, child: const Text('Undo'))
              : null),
      if (_error != null) CardError(_error!),
    ]);
  }
}
