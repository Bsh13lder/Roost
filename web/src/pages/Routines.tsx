import { RoutinesHub } from "../components/routines/RoutinesHub";

// Every routine of every bot in one place (a lazy page at /routines); the Bot brain's Routines tab shows the same.
export function Routines() {
  return (
    <div className="routines-page">
      <h1 className="routines-page__title">Routines</h1>
      <RoutinesHub />
    </div>
  );
}
