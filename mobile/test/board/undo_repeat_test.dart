import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/board/tasks/kanban_groups.dart';
import 'package:roost_mobile/board/tasks/task_actions.dart';
import 'package:roost_mobile/board/tasks/task_models.dart';

import '../fake_adapter.dart';
import '../workspace/workspace_fakes.dart';

/// Owner, 2026-12-24: finishing a repeating task makes its next copy, so Undo
/// must take that copy away again, or the task is there twice.
const plants = TaskItem(id: 'p1', title: 'Water the plants', status: 'todo', priority: 'medium');

Future<FakeAdapter> pumpButton(
  WidgetTester tester,
  Future<void> Function(TaskActions actions) press, {
  Object? next,
  int deleteStatus = 204,
}) =>
    pumpWorkspace(
      tester,
      Scaffold(
        body: Builder(
          builder: (c) => TextButton(
              onPressed: () => press(TaskActions(c)), child: const Text('go')),
        ),
      ),
      <String>[],
      extra: (o) {
        if (o.method == 'DELETE') {
          return FakeAdapter.json({'detail': 'Task not found'}, status: deleteStatus);
        }
        return FakeAdapter.json({
          ...wtask('p1', 'Water the plants'),
          if (o.uri.path.endsWith('/complete')) 'next_id': next,
        });
      },
    );

List<String> writes(FakeAdapter a) => [
      for (final r in a.requests)
        if (r.method != 'GET') '${r.method} ${r.path}'
    ];

Future<void> goAndUndo(WidgetTester tester) async {
  await tester.tap(find.text('go'));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Undo'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Undo reopens a repeating task and removes its next copy',
      (tester) async {
    final a = await pumpButton(tester, (t) => t.done(plants), next: 'p2');
    await goAndUndo(tester);
    expect(writes(a), [
      'POST /api/tasks/p1/complete',
      'POST /api/tasks/p1/reopen',
      'DELETE /api/tasks/p2',
    ]);
  });

  testWidgets('Undo of a plain task deletes nothing', (tester) async {
    final a = await pumpButton(tester, (t) => t.done(plants));
    await goAndUndo(tester);
    expect(writes(a), ['POST /api/tasks/p1/complete', 'POST /api/tasks/p1/reopen']);
  });

  testWidgets('a next copy that is already gone is no error', (tester) async {
    await pumpButton(tester, (t) => t.done(plants), next: 'p2', deleteStatus: 404);
    await goAndUndo(tester);
    expect(find.text('Task not found'), findsNothing);
  });

  testWidgets('a next copy that could not be removed says so', (tester) async {
    await pumpButton(tester, (t) => t.done(plants), next: 'p2', deleteStatus: 400);
    await goAndUndo(tester);
    expect(find.text('Task not found'), findsOneWidget);
  });

  testWidgets('a Kanban card moved to Done takes its next copy back too',
      (tester) async {
    final a = await pumpButton(
        tester, (t) => t.moveCard(plants, KanbanGroup.status, 'done', 'Done'),
        next: 'p2');
    await goAndUndo(tester);
    expect(writes(a), contains('DELETE /api/tasks/p2'));
    expect(writes(a), contains('POST /api/tasks/p1/reopen'));
  });
}
