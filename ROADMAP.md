# Roadmap

[العربية تحت](#خارطة-الطريق)

The idea behind every step: **simple outside, smart inside**. The app stays a small local program: plain JSON files, no account, no cloud, no AI calls, no outside connections.

These are plans, not promises. Each one has an issue where you can comment, propose a design, or take it.

## Next

1. **Ideas.** A place for thoughts that are not tasks yet. An idea has a title, a section and notes, and becomes a task with one click.
   *Done when:* an idea can be added from quick add, turned into a task, and archived; agents can propose ideas but not turn them into tasks.
2. **Relations.** Links between tasks, ideas, decisions and recipes, such as "came from", "blocked by" or "solved by". A task that is blocked says what it waits for.
   *Done when:* each item shows what it is linked to, both ways, and archiving one side never breaks the other.
3. **Local suggestions.** Possible duplicates and links found by comparing words on your own computer. No AI, no keys.
   *Done when:* every suggestion can be accepted, dismissed or left for later, and a dismissed one never comes back.
4. **Mind map.** A picture of the relations above. It comes after them, so that it shows real links and nothing invented.
   *Done when:* it is drawn without outside libraries, works with the keyboard, and opens the item you pick.

## Also wanted

- **English interface.** See [CONTRIBUTING.md](CONTRIBUTING.md).
- **Due dates** for tasks, with a "today" list in quick add.
- **Next task for agents.** One tool that returns the open task to work on now: highest priority, then oldest, skipping blocked ones.
- **History of a task.** What changed, when, and who did it. The data is already in `changes.ndjson`; it needs a place in the details window.
- **Mini window.** A small one that stays on top, with today's open tasks and quick add.

## Where some ideas came from

Before 1.4 we compared Zizo Hub with [flesler/mcp-tasks](https://github.com/flesler/mcp-tasks) (few tools, no duplicate tasks), [gpayer/mcp-task-manager](https://github.com/gpayer/mcp-task-manager) (next task by priority and age) and [anaskasmi/local-pm](https://github.com/anaskasmi/local-pm) (subtasks, "blocked by", history). Branches and the duplicate check are in 1.4. The rest is listed above. Only ideas were used, no code.

## Not planned

A database server, a web service, user accounts, cloud storage, or AI running inside the app. Agents connect from outside, through the connector.

---

<div dir="rtl">

# خارطة الطريق

الفكرة ورا كل خطوة: **بسيط من برّه، ذكي من جوّه**. البرنامج يفضل صغير وعلى جهازك: ملفات JSON عادية، ومن غير حساب ولا سحابة ولا AI ولا أي اتصال بالخارج.

دي خطط مش وعود. كل واحدة ليها Issue تقدر تعلّق فيه، أو تقترح شكلها، أو تشتغل عليها.

## الجاي

1. **الأفكار.** مكان للحاجات اللي لسه مابقتش مهام. الفكرة ليها عنوان وقسم وملاحظات، وبتتحول لمهمة بضغطة.
   *تبقى خلصت لما:* الفكرة تتضاف من الإضافة السريعة، وتتحول لمهمة، وتتأرشف. والوكلاء يقترحوا أفكار بس، ومايحوّلوهاش لمهام.
2. **العلاقات.** ربط بين المهام والأفكار والقرارات والوصفات، زي «جت من» أو «واقفة على» أو «اتحلت بـ». والمهمة الواقفة تقول مستنية إيه.
   *تبقى خلصت لما:* كل بند يعرض هو مربوط بإيه من الناحيتين، وأرشفة طرف ماتبوّظش التاني.
3. **اقتراحات محلية.** يلاقي المتشابه والمرتبط بمقارنة الكلام على جهازك. من غير AI ولا مفاتيح.
   *تبقى خلصت لما:* كل اقتراح يتقبل أو يترفض أو يتأجل، والمرفوض مايرجعش تاني.
4. **خريطة ذهنية.** رسم للعلاقات اللي فوق. بتيجي بعدها عشان تعرض روابط حقيقية بس.
   *تبقى خلصت لما:* تترسم من غير مكتبات خارجية، وتشتغل بالكيبورد، وتفتح البند اللي تختاره.

## مطلوب كمان

- **واجهة إنجليزية.** التفاصيل في [CONTRIBUTING.md](CONTRIBUTING.md).
- **مواعيد للمهام**، مع قايمة «النهارده» في الإضافة السريعة.
- **المهمة الجاية للوكلاء.** أداة واحدة ترجّع المهمة اللي عليها الدور: الأعلى أولوية وبعدها الأقدم، من غير الواقفة على غيرها.
- **تاريخ المهمة.** إيه اتغير وإمتى ومين عمله. البيانات موجودة في `changes.ndjson`، وناقصها مكان في شاشة التفاصيل.
- **نافذة صغيرة** تفضل ظاهرة فوق البرامج، فيها مهام النهارده والإضافة السريعة.

## أفكار جت منين

قبل 1.4 قارنّا Zizo Hub بـ [flesler/mcp-tasks](https://github.com/flesler/mcp-tasks) (أدوات قليلة ومنع التكرار) و[gpayer/mcp-task-manager](https://github.com/gpayer/mcp-task-manager) (المهمة الجاية بالأولوية والأقدمية) و[anaskasmi/local-pm](https://github.com/anaskasmi/local-pm) (مهام فرعية و«واقفة على» وتاريخ التعديلات). الفروع ومنع التكرار دخلوا 1.4، والباقي مكتوب فوق. أخدنا أفكار بس، من غير كود.

## مش في الخطة

سيرفر قواعد بيانات، أو موقع، أو حسابات مستخدمين، أو تخزين سحابي، أو AI شغال جوه البرنامج. الوكلاء بيتوصلوا من برّه، عن طريق الوسيط.

</div>
