// Shapes for sessions (backend: app/features/sessions/models.py). A session is one chat with
// the board.

export type Session = {
  chat_id: string;
  business_id: string;
  title: string;
  created_at: string;
  last_active_at: string;
};

export type Message = {
  message_id: string;
  seq: number;
  role: "founder" | "board";
  content: string;
  created_at: string;
};

export type SessionWithMessages = { session: Session; messages: Message[] };
