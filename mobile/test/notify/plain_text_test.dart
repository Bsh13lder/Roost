import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/notify/plain_text.dart';

void main() {
  group('plainText', () {
    test('drops emphasis, code marks, headings, quotes and bullets', () {
      expect(plainText('## Plan **Done.** and __also__ *really* _new_ ~~old~~ `npm test`'),
          'Plan Done. and also really new old npm test');
      expect(plainText('> Quoted line'), 'Quoted line');
      expect(plainText('- one\n* two\n+ three\n1. four\n2) five'), 'one two three four five');
      expect(plainText('- [ ] open\n- [x] done'), 'open done');
    });

    test('keeps a link or wikilink as its words', () {
      expect(plainText('See [the docs](https://docs.example/x) and ![a cat](cat.png).'), 'See the docs and a cat.');
      expect(plainText('Open [[Garden plan]] or [[Garden plan|my garden]].'), 'Open Garden plan or my garden.');
    });

    test('removes HTML tags and decodes the common entities', () {
      expect(plainText('<p>Hello <b>there</b></p><br/>friend'), 'Hello there friend');
      expect(plainText('Tom &amp; Jerry &lt;3 &quot;hi&quot; it&#39;s&nbsp;fine'), 'Tom & Jerry <3 "hi" it\'s fine');
      expect(plainText('&amp;lt;b&amp;gt;'), '&lt;b&gt;');
      expect(plainText('a &lt;b&gt; tag'), 'a <b> tag');
    });

    test('drops code fences, rules and table walls', () {
      expect(plainText('```dart\nprint(1);\n```'), 'print(1);');
      expect(plainText('Week\n\n---\n| Day | Task |\n| --- | :---: |\n| Mon | Dentist |'), 'Week Day Task Mon Dentist');
    });

    test('collapses whitespace', () {
      expect(plainText('  a\n\n  b\t c  '), 'a b c');
      expect(plainText(''), '');
    });

    test('leaves ordinary punctuation alone', () {
      expect(plainText('2 * 3 = 6, 2*3, snake_case_name, rated 5 *, a_b'),
          '2 * 3 = 6, 2*3, snake_case_name, rated 5 *, a_b');
      expect(plainText('Price: 3 - 4 EUR #1 in town > 2 < 5'), 'Price: 3 - 4 EUR #1 in town > 2 < 5');
    });

    test('drops a half-streamed bold mark', () {
      expect(plainText('**Cut off before the end'), 'Cut off before the end');
    });

    test('keeps an escaped mark as the mark itself', () {
      expect(plainText(r'5 \* 3, \_id\_, \[not a link\](x), \# no heading, a\\b'),
          r'5 * 3, _id_, [not a link](x), # no heading, a\b');
      expect(plainText(r'\*\*not bold\*\*'), '**not bold**');
    });
  });

  group('firstPlainLine', () {
    test('is the first line with words once cleaned', () {
      expect(firstPlainLine('```\n\n## **Inbox checked**\nTwo new.'), 'Inbox checked');
      expect(firstPlainLine('<p>Hello</p><p>World</p>'), 'Hello');
      expect(firstPlainLine('---\n\n'), '');
    });
  });
}
