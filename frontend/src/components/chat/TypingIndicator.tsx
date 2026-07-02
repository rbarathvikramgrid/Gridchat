import React from "react";

export default function TypingIndicator({ usernames }: { usernames: string[] }) {
  if (usernames.length === 0) return null;
  const text = usernames.length === 1
    ? `${usernames[0]} is typing…`
    : `${usernames.slice(0, -1).join(", ")} and ${usernames.at(-1)} are typing…`;

  return (
    <div style={{ color: "#94a3b8", fontSize: 12, padding: "4px 8px", fontStyle: "italic" }}>
      {text}
    </div>
  );
}
