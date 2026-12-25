/// Private names (docs/plans/2026-12-04-roost-private-names-design.md): the
/// words, as on the web (web/src/components/privacy/constants.ts).
const privateNamesTitle = 'Private names';
const privacyGroupTitle = 'Privacy';
const privateNamesEmpty = 'No private names yet.';
const privateNamesNote =
    'Roost hides these from the AI on every call and puts the real name back in what you read. '
    'Capital letters and accents do not matter.';
const addName = 'Add a name';
const editName = 'Edit a name';
const hideAName = 'Hide a name…';
const whatWasHidden = 'What was hidden';
const hiddenEmpty = 'Nothing was hidden in this chat.';
const hiddenNote =
    'Roost shows these here only. Placeholders are what the AI saw instead of the real value.';
const alwaysHide = 'Always hide';
const findNamesNote =
    "Roost looks for people's names in what you write and suggests them here. "
    'Nothing is hidden until you tap Hide.';
const suggestionsTitle = 'Found in your chats';
const hideAction = 'Hide';
const dontHideAction = "Don't hide";
const noteLabel = 'Who is this?';
const noteHint = 'Optional. A few words the AI sees, like "my lawyer".';
const noteMaxChars = 40; // roost.privacy.constants.NAME_NOTE_MAX_CHARS
String seenTimes(int seen) => 'seen $seen times';
const findNamesLabel = "Also find names I didn't list (uses about 300 MB, may miss some)";
const nameLabel = 'Name';
const kindLabel = 'Kind';
const variantsLabel = 'Other spellings';
const variantsHint = 'Nicknames or other spellings, separated by commas.';
const nameMaxChars = 80; // roost.privacy.constants.NAME_MAX_CHARS
const modelPollInterval = Duration(seconds: 3);

const modelStateWords = {
  'missing': '',
  'downloading': 'Downloading…',
  'ready': 'Ready',
  'failed': 'The download failed. Switch it off and on to try again.',
};

String deleteNameQuestion(String name) => 'Stop hiding $name? It will go to the AI as written.';

List<String> parseVariants(String text) => [
  for (final part in text.split(','))
    if (part.trim().isNotEmpty) part.trim(),
];

/// One listed name. `kind` is `person` or `business`.
class PrivateName {
  const PrivateName({
    required this.id,
    required this.kind,
    required this.name,
    required this.variants,
    this.note = '',
  });

  final String id;
  final String kind;
  final String name;
  final List<String> variants;
  final String note;

  factory PrivateName.fromJson(Map<String, dynamic> json) => PrivateName(
    id: json['id'] as String,
    kind: json['kind'] == 'business' ? 'business' : 'person',
    name: json['name'] as String? ?? '',
    variants: List.unmodifiable([for (final v in (json['variants'] as List? ?? const [])) '$v']),
    note: json['note'] as String? ?? '',
  );

  String get detail => [kind == 'person' ? 'Person' : 'Business', ...variants].join(' · ');
}

/// A name the finder saw in your chats; nothing is hidden until you tap Hide.
class NameSuggestion {
  const NameSuggestion({required this.id, required this.name, required this.seen});

  final String id;
  final String name;
  final int seen;

  factory NameSuggestion.fromJson(Map<String, dynamic> json) => NameSuggestion(
    id: json['id'] as String,
    name: json['name'] as String? ?? '',
    seen: (json['seen'] as num?)?.toInt() ?? 1,
  );
}

class PrivacySettings {
  const PrivacySettings({required this.findNames, required this.model});

  final bool findNames;
  final String model;

  factory PrivacySettings.fromJson(Map<String, dynamic> json) => PrivacySettings(
    findNames: json['find_names'] == true,
    model: json['model'] as String? ?? 'missing',
  );

  bool get downloading => findNames && model == 'downloading';
  String get stateWords => findNames ? (modelStateWords[model] ?? '') : '';
}

/// One row of What was hidden; `kind` is person, business or address.
class HiddenRow {
  const HiddenRow({
    required this.placeholder,
    required this.kind,
    required this.value,
    required this.listed,
  });

  final String placeholder;
  final String kind;
  final String value;
  final bool listed;

  factory HiddenRow.fromJson(Map<String, dynamic> json) => HiddenRow(
    placeholder: json['placeholder'] as String? ?? '',
    kind: json['kind'] as String? ?? '',
    value: json['value'] as String? ?? '',
    listed: json['listed'] == true,
  );

  HiddenRow asListed() =>
      HiddenRow(placeholder: placeholder, kind: kind, value: value, listed: true);

  bool get canAlwaysHide => !listed && kind != 'address';
}
