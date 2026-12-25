import { apiRequest } from "./client";
import type { BotOut } from "./types";

// Private mode (privacy P4): no memories, a short history and nothing saved for later; answers the updated bot.
export const setPrivateMode = (botId: string, on: boolean) =>
  apiRequest<BotOut>("PUT", `/api/bots/${encodeURIComponent(botId)}/private-mode`, { on });
