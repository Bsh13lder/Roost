import 'package:flutter/material.dart';

import '../../theme/tokens.dart';
import 'card_base.dart';

/// The server's SECRET_VALUE_MAX_CHARS.
const secretMaxChars = 256;

/// The server's VAULT_USERNAME_MAX_CHARS.
const nameMaxChars = 254;

/// The sign-in form's name box beside a password (owner, 2026-12-01).
const _nameWords = {'email': 'email', 'username': 'user name'};

String secretExplanation(String host, String kind, String botName, [String? nameField]) {
  final name = _nameWords[nameField];
  if (name != null) {
    return "Type your $host $name and $kind; they go straight into the boxes on $botName's computer. "
        'The bot never sees them.';
  }
  return "Type your $host $kind; it goes straight into the box on $botName's computer. The bot never sees it.";
}

/// The Sign-in card's masked field (B3; on the phone since owner, 2026-11-05,
/// "like Grok: a small field in the chat for my id, password or code"). The
/// value lives only in this field, goes to the server on Send, and the field
/// empties at once whatever the answer.
class SecretField extends StatefulWidget {
  const SecretField(
      {super.key,
      required this.host,
      required this.kind,
      required this.botName,
      required this.busy,
      required this.onSend,
      this.nameField});

  final String host, kind, botName;
  /// "email" or "username": the form's name box, shown above a password
  /// (owner, 2026-12-01); null for none.
  final String? nameField;
  final bool busy;
  /// The value, for a password whether Save in Vault and Keep me signed in
  /// are ticked (null for a code), and the name ("" when none was typed).
  final Future<void> Function(String value, bool? save, String name, bool? keep) onSend;

  @override
  State<SecretField> createState() => _SecretFieldState();
}

class _SecretFieldState extends State<SecretField> {
  final _text = TextEditingController();
  final _name = TextEditingController();

  /// Save in Vault (owner, 2026-11-08): on by default, for a password only.
  bool _save = true;

  /// Keep me signed in (owner, 2026-12-03): Roost ticks the sign-in form's
  /// own box to match; on by default, for a password only.
  bool _keep = true;

  @override
  void dispose() {
    _text.dispose();
    _name.dispose();
    super.dispose();
  }

  void _send() {
    final typed = _text.text;
    final name = _hasName ? _name.text.trim() : '';
    _text.clear(); // the name stays for a retry; the card folds once it clears
    setState(() {});
    final password = widget.kind == 'password';
    if (typed.isNotEmpty) widget.onSend(typed, password ? _save : null, name, password ? _keep : null);
  }

  bool get _hasName => widget.kind == 'password' && _nameWords.containsKey(widget.nameField);

  Widget _nameBox() {
    final email = widget.nameField == 'email';
    return Padding(
      padding: const EdgeInsets.only(bottom: Tokens.space2),
      child: TextField(
        key: const Key('secret-name'),
        controller: _name,
        enableSuggestions: false,
        autocorrect: false,
        enabled: !widget.busy,
        maxLength: nameMaxChars,
        keyboardType: email ? TextInputType.emailAddress : TextInputType.text,
        autofillHints: [email ? AutofillHints.email : AutofillHints.username],
        decoration: InputDecoration(
            isDense: true, counterText: '', hintText: email ? 'Email' : 'User name'),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final code = widget.kind == 'code';
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(secretExplanation(widget.host, widget.kind, widget.botName, _hasName ? widget.nameField : null),
          style: const TextStyle(color: Tokens.textSecondary)),
      const SizedBox(height: Tokens.space2),
      if (_hasName) _nameBox(),
      Row(children: [
        Expanded(
          child: TextField(
            key: const Key('secret-field'),
            controller: _text,
            obscureText: true,
            enableSuggestions: false,
            autocorrect: false,
            enabled: !widget.busy,
            maxLength: secretMaxChars,
            keyboardType: code ? TextInputType.number : TextInputType.visiblePassword,
            autofillHints: [code ? AutofillHints.oneTimeCode : AutofillHints.password],
            decoration: InputDecoration(
                isDense: true, counterText: '', hintText: 'Your ${widget.kind}'),
            onChanged: (_) => setState(() {}),
            onSubmitted: (_) => _send(),
          ),
        ),
        const SizedBox(width: Tokens.space2),
        CardButton('Send',
            primary: true,
            onPressed: widget.busy || _text.text.isEmpty ? null : _send),
      ]),
      if (!code)
        CheckboxListTile(
          key: const Key('secret-save'),
          dense: true,
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          title: const Text('Save in Vault'),
          value: _save,
          onChanged: widget.busy ? null : (v) => setState(() => _save = v ?? false),
        ),
      if (!code)
        CheckboxListTile(
          key: const Key('secret-keep'),
          dense: true,
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          title: const Text('Keep me signed in'),
          value: _keep,
          onChanged: widget.busy ? null : (v) => setState(() => _keep = v ?? false),
        ),
    ]);
  }
}
