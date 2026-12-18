"use client";

// One session: its messages, and the box to ask the board.

import Link from "next/link";

import { getSession, MessageList } from "@/features/sessions";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { AskBoard } from "./AskBoard";

export function SessionRoom({ chatId }: { chatId: string }) {
  const { data, error, loading, reload } = useLoad(`session:${chatId}`, () => getSession(chatId));
  if (loading && !data) return <Loading />;
  if (error) return <ErrorLine text={error} />;
  if (!data) return null;

  return (
    <>
      <p>
        <Link href={`/businesses/${data.session.business_id}`}>Back to the business</Link>
      </p>
      <h1>{data.session.title}</h1>
      <MessageList messages={data.messages} />
      <h2>Ask the board</h2>
      <AskBoard chatId={chatId} businessId={data.session.business_id} onFinished={reload} />
    </>
  );
}
