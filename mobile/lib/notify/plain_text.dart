/// Markdown or HTML as plain words, for a notification's title and body
/// and a chat-list preview: a bot's reply or Report is markdown, and the
/// phone's notification shows text as it is, marks and all.
library;

// A block-level tag ends a line; any other tag just goes.
final _blockTag = RegExp(r'<\s*(br|/?p|/?div|/?li|/?h[1-6]|/?tr|/?ul|/?ol|/?blockquote)\b[^>]*>', caseSensitive: false);
final _anyTag = RegExp(r'<!--[\s\S]*?-->|</?[a-zA-Z][^>]*>');

// One pass, so a written "&amp;lt;" comes back as "&lt;", never "<".
const _entities = {
  '&amp;': '&',
  '&lt;': '<',
  '&gt;': '>',
  '&quot;': '"',
  '&#39;': "'",
  '&#x27;': "'",
  '&nbsp;': ' ',
};
final _entity = RegExp(_entities.keys.map(RegExp.escape).join('|'));

final _image = RegExp(r'!\[([^\]]*)\]\([^)]*\)');
final _link = RegExp(r'\[([^\]]*)\]\([^)]*\)');
final _wikilink = RegExp(r'\[\[([^\]|]*)(?:\|([^\]]*))?\]\]');

// Line marks: a fence, a rule, a table's rule row, a heading, quotes, a bullet, a task box.
final _fence = RegExp(r'^\s*(```|~~~).*$');
final _rule = RegExp(r'^\s*([-*_]\s*){3,}$');
final _tableRule = RegExp(r'^\s*\|?(\s*:?-{3,}:?\s*\|)+(\s*:?-{3,}:?\s*)?$');
final _lineLead = RegExp(r'^\s*((>\s?)+|#{1,6}\s+)*(([-*+]|\d+[.)])\s+)?(\[[ xX]\]\s+)?');
final _cellWall = RegExp(r'\s*\|\s*');

// Paired marks with words inside; "2 * 3" and snake_case stay as they are.
final _strong = RegExp(r'(\*\*|~~)(\S(?:.*?\S)?)\1');
final _strongUnder = RegExp(r'(^|[^\w])__(\S(?:.*?\S)?)__(?!\w)');
final _emphasis = RegExp(r'(^|[\s(\[])[*_]([^*_\s](?:[^*_]*[^*_\s])?)[*_](?=[\s).,!?:;\]]|$)');
final _code = RegExp(r'`+([^`]*)`+');
final _strayStrong = RegExp(r'(^|\s)\*\*(?=\S)|(?<=\S)\*\*(?=\s|$)');
final _space = RegExp(r'\s+');

// A backslash-escaped mark ("\*", "\[") is the mark itself: it hides as a
// private-use character while the marks are read, then comes back.
const _escapable = r'\`*_{}[]()#+-.!>|~<';
const _hideBase = 0xE000;
final _escaped = RegExp(r'\\([\\`*_{}\[\]()#+\-.!>|~<])');
final _hidden = RegExp(
    '[${String.fromCharCode(_hideBase)}-${String.fromCharCode(_hideBase + _escapable.length - 1)}]');

String _hide(String text) => text.replaceAllMapped(
    _escaped, (m) => String.fromCharCode(_hideBase + _escapable.indexOf(m[1]!)));

String _unhide(String text) =>
    text.replaceAllMapped(_hidden, (m) => _escapable[m[0]!.codeUnitAt(0) - _hideBase]);

String _decode(String text) => text.replaceAllMapped(_entity, (m) => _entities[m[0]]!);

String _cleanLine(String line) {
  if (_fence.hasMatch(line) || _rule.hasMatch(line) || _tableRule.hasMatch(line)) return '';
  final words = line
      .replaceFirst(_lineLead, '')
      .replaceAll(_cellWall, ' ')
      .replaceAllMapped(_code, (m) => m[1] ?? '')
      .replaceAllMapped(_strong, (m) => m[2] ?? '')
      .replaceAllMapped(_strongUnder, (m) => '${m[1]}${m[2]}')
      .replaceAllMapped(_emphasis, (m) => '${m[1]}${m[2]}')
      .replaceAllMapped(_strayStrong, (m) => m[1] ?? '');
  return _unhide(_decode(words)).replaceAll(_space, ' ').trim();
}

/// [text]'s lines as plain words, one entry per source line (some empty).
List<String> _plainLines(String text) {
  final flat = _hide(text)
      .replaceAll(_blockTag, '\n')
      .replaceAll(_anyTag, '')
      .replaceAllMapped(_image, (m) => m[1] ?? '')
      .replaceAllMapped(_wikilink, (m) => (m[2] ?? '').trim().isNotEmpty ? m[2]! : m[1] ?? '')
      .replaceAllMapped(_link, (m) => m[1] ?? '');
  return [for (final line in flat.split('\n')) _cleanLine(line)];
}

/// [text] (markdown or HTML) as one line of plain words.
String plainText(String text) =>
    _plainLines(text).where((l) => l.isNotEmpty).join(' ').replaceAll(_space, ' ').trim();

/// The first line of [text] that still has words once cleaned ('' when none).
String firstPlainLine(String text) =>
    _plainLines(text).firstWhere((l) => l.isNotEmpty, orElse: () => '');
