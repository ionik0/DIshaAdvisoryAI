"use client";

// One session: its messages, and the box to ask the board.

import Link from "next/link";

import { getSession, MessageList } from "@/features/sessions";
import { useLoad } from "@/shared/lib/useLoad";
import { ArrowLeftIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { AskBoard } from "./AskBoard";

export function SessionRoom({ chatId }: { chatId: string }) {
  const { data, error, loading, reload } = useLoad(`session:${chatId}`, () => getSession(chatId));
  if (loading && !data) return <Loading />;
  if (error) return <ErrorLine text={error} />;
  if (!data) return null;

  return (
    <>
      <Button asChild variant="ghost" size="sm" className="-ml-3 mb-8">
        <Link href={`/businesses/${data.session.business_id}`}>
          <ArrowLeftIcon aria-hidden="true" />
          Back to the business
        </Link>
      </Button>
      <p className="eyebrow mb-4">Session</p>
      <h1 className="text-4xl md:text-5xl">{data.session.title}</h1>
      <MessageList messages={data.messages} />
      <h2>Ask the board</h2>
      <AskBoard chatId={chatId} businessId={data.session.business_id} onFinished={reload} />
    </>
  );
}
