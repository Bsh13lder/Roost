import type { MessageOut } from "../../api/types";
import { AlertIcon } from "../approvals/icons";

// A failure notice ("It didn't run: …", "Nothing was uploaded: …") as one quiet pill with an alert icon. Several
// identical ones in a row arrive as one with a count.
export function FailureLine({ message, count }: { message: MessageOut; count?: number }) {
  return (
    <li className="message message--failure" data-message-id={message.id}>
      <AlertIcon />
      <span className="message--failure__text">{message.body}</span>
      {count && count > 1 ? <span className="message--failure__count" aria-label={`${count} times`}>×{count}</span> : null}
    </li>
  );
}
