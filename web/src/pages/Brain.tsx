import { Suspense, lazy } from "react";
import { useSearchParams } from "react-router-dom";
import { useLiveState } from "../hooks/useLiveStore";
import { Tabs, type TabItem } from "../ui/Tabs";
import { ALL_BOTS, BotFilter } from "../components/brain/BotFilter";
import { BrainDecisions } from "../components/brain/BrainDecisions";
import { BrainMemories } from "../components/brain/BrainMemories";
import { QuestionBook } from "../components/questions/QuestionBook";
import { RoutinesHub } from "../components/routines/RoutinesHub";

// The Skills list and its editor are their own chunk (shared with a bot's Settings fold).
const SkillsSection = lazy(() => import("../components/skills/SkillsSection"));

export type BrainTab = "skills" | "memories" | "routines" | "decisions" | "questions";

export const BRAIN_TABS: ReadonlyArray<TabItem<BrainTab>> = [
  { id: "skills", label: "Skills" },
  { id: "memories", label: "Memories" },
  { id: "routines", label: "Routines" },
  { id: "decisions", label: "Decisions" },
  { id: "questions", label: "Questions" },
];

const isTab = (value: string | null): value is BrainTab => BRAIN_TABS.some((tab) => tab.id === value);

function TabBody({ tab, botId }: { tab: BrainTab; botId?: string }) {
  switch (tab) {
    case "skills":
      return (
        <Suspense fallback={<p className="brain-list__empty">Loading&hellip;</p>}>
          <SkillsSection botId={botId} showMaker />
        </Suspense>
      );
    case "memories":
      return <BrainMemories botId={botId} />;
    case "routines":
      return <RoutinesHub botId={botId} />;
    case "decisions":
      return <BrainDecisions botId={botId} />;
    case "questions":
      return <QuestionBook key={botId ?? ALL_BOTS} botId={botId}
        emptyText="No open questions. When a bot wonders something while it works alone, it asks here." />;
  }
}

// The Bot brain (a lazy page at /brain): everything your bots know and do in one place, Skills · Memories ·
// Routines · Decisions · Questions, for every bot or one. The tab and the bot live in the URL (?tab=, ?bot=).
export function Brain() {
  const bots = Object.values(useLiveState().bots);
  const [params, setParams] = useSearchParams();
  const tab: BrainTab = isTab(params.get("tab")) ? (params.get("tab") as BrainTab) : "skills";
  const asked = params.get("bot");
  const botId = asked && bots.some((bot) => bot.id === asked) ? asked : undefined;
  const pick = (next: Partial<{ tab: BrainTab; bot: string }>) => {
    const merged = { tab, bot: botId ?? ALL_BOTS, ...next };
    setParams(merged.bot === ALL_BOTS ? { tab: merged.tab } : { tab: merged.tab, bot: merged.bot }, { replace: true });
  };
  const head = (
    <div className="brain-page__head">
      <h1 className="brain-page__title">Bot brain</h1>
      <BotFilter bots={bots} value={botId ?? ALL_BOTS} onChange={(bot) => pick({ bot })} />
    </div>
  );
  return (
    <div className="brain-page">
      <Tabs label="Bot brain" tabs={BRAIN_TABS} value={tab} onChange={(next) => pick({ tab: next })} variant="line"
        head={head} panelClassName="brain-page__panel">
        <TabBody tab={tab} botId={botId} />
      </Tabs>
    </div>
  );
}
