import 'package:flutter/material.dart';

import '../../theme/accent.dart';
import '../../theme/tokens.dart';
import '../web_mark.dart';
import 'approval_answers.dart';
import 'approval_cards.dart';
import 'card_base.dart';
import 'send_card.dart' show DraftRow, draftRowKey;

/// An Open card (roost/talk/new_site.py): the bot wants a site you didn't name; its button says Open.
bool opensSite(Json card) {
  final steps = jsonList(card['steps']);
  if (steps.length != 1) return false;
  final step = steps.first;
  return step['tool'] == 'open_page' && step['floor'] == 'new_site';
}

/// The picture card (owner, 2026-12-05): upload_picture, picture first.
bool isUploadStep(Json step) => step['tool'] == 'upload_picture';

/// A closed card as one small centred pill (a check for yes, a cross for no).
Widget closedPill(Json card) {
  final state = str(card['state']);
  final yes = state == 'approved' || state == 'edited';
  if (state == 'expired' || state == 'failed') {
    return AnsweredPill(closedLine(card),
        icon: Icons.info_outline_rounded, iconColor: Tokens.textFaint);
  }
  return AnsweredPill(closedLine(card),
      icon: yes ? Icons.check_rounded : Icons.close_rounded,
      iconColor: yes ? Tokens.okIcon : Tokens.textFaint);
}

/// The host a step names in its Site row, or null.
String? stepHost(Json step) {
  for (final r in jsonList(step['rows'])) {
    if (str(r['key']) == 'site' && str(r['value']).isNotEmpty) {
      return str(r['value']);
    }
  }
  return null;
}

/// The muted line under the question: its detail and the few plain rows, in words.
String stepSubline(Json step, {bool skipSite = false}) {
  final parts = <String>[];
  if (str(step['detail']).isNotEmpty) parts.add(str(step['detail']));
  // The upload card says it all in its title, picture and chips.
  if (isUploadStep(step)) return parts.join(' · ');
  final rows = [
    for (final r in jsonList(step['rows']))
      if (!str(r['key']).startsWith(draftRowKey) &&
          !(skipSite && str(r['key']) == 'site') &&
          str(r['value']).isNotEmpty)
        '${str(r['label'])}: ${str(r['value'])}'
  ];
  parts.addAll(rows.take(2));
  if (step['floor'] != null) parts.add('Always asks');
  return parts.join(' · ');
}

IconData _tileIcon(Json step) => switch (str(step['tool'])) {
      'upload_picture' => Icons.image_outlined,
      'click' || 'type' || 'press_key' => Icons.touch_app_outlined,
      'open_page' => Icons.public,
      _ => Icons.bolt_rounded,
    };

/// The Ask card, cozy: a tinted tile, the question, one muted line, the
/// button's picture, two pill buttons and a quiet "Allow for this session".
/// A Purchase card (purchase_fields.dart) names itself with [label], puts its
/// own rows in [extra] and answers Allow through [onAllow].
Widget buildAskCard(CardCtx<Json> ctx, Json card,
    {String? label, Widget? extra, VoidCallback? onAllow}) {
  final id = str(card['id']);
  void send(String a) => ctx.act((api) => answerApproval(api, id, a));
  final opens = opensSite(card);
  final steps = jsonList(card['steps']);
  final fromWeb = (card['from_web'] ?? card['tainted']) == true;
  final onYes = ctx.busy ? null : onAllow ?? () => send('yes');
  final onNo = ctx.busy ? null : () => send('no');
  return Semantics(
    container: true,
    label: label ?? (steps.isEmpty ? 'Ask' : str(steps.first['title'])),
    child: CardShell(
      padding: const EdgeInsets.all(Tokens.space3),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        for (final (i, s) in steps.indexed)
          _AskStep(cardId: id, index: i, step: s),
        if (fromWeb)
          const Padding(
              padding: EdgeInsets.only(left: Tokens.space2),
              child: Align(alignment: Alignment.centerLeft, child: WebMark())),
        ?extra,
        if (ctx.error != null) CardError(ctx.error!),
        const SizedBox(height: Tokens.space3),
        Row(children: [
          Expanded(
              child: CardButton(opens ? 'Open' : 'Allow',
                  primary: true, onPressed: onYes)),
          const SizedBox(width: Tokens.space2),
          Expanded(
              child: CardButton(opens ? "Don't open" : "Don't allow",
                  onPressed: onNo)),
        ]),
        if (card['session_offer'] == true)
          Center(
            child: TextButton(
              style: const ButtonStyle(
                  foregroundColor: WidgetStatePropertyAll(Tokens.textSecondary)),
              onPressed: ctx.busy ? null : () => send('yes_session'),
              child: const Text('Allow for this session'),
            ),
          ),
      ]),
    ),
  );
}

class _AskStep extends StatelessWidget {
  const _AskStep({required this.cardId, required this.index, required this.step});
  final String cardId;
  final int index;
  final Json step;

  @override
  Widget build(BuildContext context) {
    final upload = isUploadStep(step);
    final host = stepHost(step);
    final sub = stepSubline(step, skipSite: upload && host != null);
    final diff = step['diff'] is Map ? (step['diff'] as Map) : null;
    final picture = pictureTools.contains(step['tool']);
    return Padding(
      padding: const EdgeInsets.only(bottom: Tokens.space2),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (upload)
          CropImage(
              cardId: cardId,
              index: index,
              frameHeight: Tokens.uploadPictureHeight,
              overlay: _PictureChips(host: host, place: pictureOf(step)))
        else if (picture)
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(Tokens.space2),
            decoration: BoxDecoration(
                color: Tokens.cropWell,
                borderRadius: BorderRadius.circular(Tokens.radiusCrop - 2)),
            child: Center(child: CropImage(cardId: cardId, index: index)),
          ),
        Padding(
          padding: EdgeInsets.fromLTRB(
              Tokens.space2, upload || picture ? Tokens.space3 : Tokens.space1, Tokens.space2, 0),
          child: upload
              ? _Heading(step: step, sub: sub, tile: false)
              : _Heading(step: step, sub: sub, tile: true),
        ),
        for (final r in jsonList(step['rows']))
          if (str(r['key']).startsWith(draftRowKey))
            Padding(
              padding: const EdgeInsets.only(top: Tokens.space2),
              child: DraftRow(label: str(r['label']), text: str(r['value'])),
            ),
        if (step['tainted_basis'] == true)
          const Padding(
            padding: EdgeInsets.only(left: Tokens.space2, top: Tokens.space1),
            child: Text(fromWebBadge,
                style: TextStyle(color: Tokens.danger, fontSize: Tokens.fsCaption)),
          ),
        if (diff != null && str(diff['text']).isNotEmpty)
          ExpansionTile(
            tilePadding: const EdgeInsets.symmetric(horizontal: Tokens.space2),
            title: Text('Changes +${diff['plus']} −${diff['minus']}',
                style: const TextStyle(fontSize: Tokens.fsLabel)),
            children: [
              SelectableText(str(diff['text']),
                  style: const TextStyle(
                      fontFamily: 'monospace', fontSize: Tokens.fsCaption)),
            ],
          ),
      ]),
    );
  }
}

class _Heading extends StatelessWidget {
  const _Heading({required this.step, required this.sub, required this.tile});
  final Json step;
  final String sub;
  final bool tile;

  @override
  Widget build(BuildContext context) {
    final words = Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(str(step['title']),
          style: const TextStyle(
              fontSize: Tokens.fsLead, fontWeight: FontWeight.w600)),
      if (sub.isNotEmpty)
        Padding(
          padding: const EdgeInsets.only(top: 2),
          child: Text(sub,
              style: const TextStyle(
                  color: Tokens.textSecondary, fontSize: Tokens.fsBody)),
        ),
    ]);
    if (!tile) return words;
    return Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Container(
        width: Tokens.iconTile,
        height: Tokens.iconTile,
        decoration: BoxDecoration(
            color: AccentColors.of(context).tint,
            borderRadius: BorderRadius.circular(Tokens.radiusMd)),
        child: Icon(_tileIcon(step), size: 20, color: AccentColors.of(context).strong),
      ),
      const SizedBox(width: Tokens.space3),
      Expanded(child: words),
    ]);
  }
}

/// "1 of 4" from the step's Picture row ("Picture 1 of 4 you sent in this chat"), or null.
String? pictureOf(Json step) {
  for (final r in jsonList(step['rows'])) {
    if (str(r['key']) != 'picture_row') continue;
    final m = RegExp(r'(\d+) of (\d+)').firstMatch(str(r['value']));
    if (m != null) return '${m[1]} of ${m[2]}';
  }
  return null;
}

/// The chips over the picture's bottom edge: the site on the left, which picture on the right.
class _PictureChips extends StatelessWidget {
  const _PictureChips({required this.host, required this.place});
  final String? host;
  final String? place;

  @override
  Widget build(BuildContext context) => Row(children: [
        if (host != null) _SiteChip(host!),
        const Spacer(),
        if (place != null)
          Container(
            key: const Key('picture-place'),
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
            decoration: BoxDecoration(
                color: Tokens.chipOnPicture,
                borderRadius: BorderRadius.circular(Tokens.radiusPill)),
            child: Text(place!,
                style: const TextStyle(
                    color: Tokens.textSecondary, fontSize: Tokens.fsLabel)),
          ),
      ]);
}

/// The site a picture goes to, over the picture's bottom left.
class _SiteChip extends StatelessWidget {
  const _SiteChip(this.host);
  final String host;

  @override
  Widget build(BuildContext context) => Container(
        key: const Key('site-chip'),
        padding: const EdgeInsets.fromLTRB(8, 6, 10, 6),
        decoration: BoxDecoration(
            color: Tokens.chipOnPicture,
            borderRadius: BorderRadius.circular(Tokens.radiusPill)),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          const Icon(Icons.public, size: 14, color: Tokens.textSecondary),
          const SizedBox(width: 6),
          Text(host,
              style: const TextStyle(
                  color: Tokens.text, fontSize: Tokens.fsLabel)),
        ]),
      );
}
