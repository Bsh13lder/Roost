// The eighteen stored avatar shapes and their labels, from web/src/components/robot/lensbot.ts and
// look.ts. Each one draws as one of six screens (screenbot_geometry.dart, Screenbots 2026-11-14).

/// One stored shape: its id and the label the Edit look picker shows.
class LensSpec {
  const LensSpec(this.id, this.label);

  final String id;
  final String label;
}

const lensSpecs = <LensSpec>[
  LensSpec('mochi', 'Mochi'), LensSpec('loaf', 'Loaf'), LensSpec('gumdrop', 'Gumdrop'),
  LensSpec('pebble', 'Pebble'), LensSpec('bun', 'Bun'), LensSpec('acorn', 'Acorn'),
  LensSpec('marsh', 'Marshmallow'), LensSpec('dumpling', 'Dumpling'), LensSpec('muffs', 'Muffs'),
  LensSpec('squish', 'Squish'), LensSpec('cub', 'Cub'), LensSpec('sprout', 'Sprout'),
  LensSpec('cheeky', 'Cheeky'), LensSpec('tower', 'Tower'), LensSpec('helmet', 'Helmet'),
  LensSpec('bell', 'Bell'), LensSpec('puck', 'Puck'), LensSpec('pod', 'Pod'),
];

const lensbotShapes = [
  'mochi', 'loaf', 'gumdrop', 'pebble', 'bun', 'acorn', 'marsh', 'dumpling', //
  'muffs', 'squish', 'cub', 'sprout', 'cheeky', 'tower', 'helmet', 'bell',
  'puck', 'pod',
];

/// Older stored shapes draw as one of the eighteen (look.ts LEGACY_SHAPE_TO_LENSBOT).
const legacyShapeToLensbot = <String, String>{
  'dome': 'mochi', 'tall': 'marsh', 'wide': 'squish', 'round': 'bun',
  'droopy': 'gumdrop', 'spire': 'acorn', 'comet': 'pebble', 'cape': 'helmet',
  'puff': 'cub', 'hooded': 'bell', 'classic': 'mochi', 'soft': 'bun',
  'cube': 'helmet', 'monitor': 'bell', 'egg': 'cub', 'pear': 'gumdrop',
  'plump': 'pebble', 'crest': 'acorn',
};

String lensbotShape(String shape) {
  if (lensbotShapes.contains(shape)) return shape;
  return legacyShapeToLensbot[shape] ?? 'mochi';
}

LensSpec lensSpec(String shape) {
  final id = lensbotShape(shape);
  return lensSpecs.firstWhere((s) => s.id == id);
}

const botRoles = [
  'general', 'tasks', 'code', 'seo', 'money', 'social', 'research', 'writer', //
];
const roleLabels = <String, String>{
  'general': 'General', 'tasks': 'Tasks', 'code': 'Code', 'seo': 'SEO',
  'money': 'Money', 'social': 'Social', 'research': 'Research', 'writer': 'Writer',
};

/// The editor's twelve swatches (palette.ts ROBOT_COLORS).
const robotColours = <(String, String)>[
  ('#8b5cf6', 'Violet'), ('#3b82f6', 'Blue'), ('#14b8a6', 'Teal'),
  ('#22c55e', 'Green'), ('#f97316', 'Orange'), ('#ec4899', 'Pink'),
  ('#ef4444', 'Red'), ('#eab308', 'Yellow'), ('#6366f1', 'Indigo'),
  ('#84cc16', 'Lime'), ('#ffffff', 'White'), ('#9ca3af', 'Grey'),
];
