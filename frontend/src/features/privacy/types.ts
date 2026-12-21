// What the backend answers after a deletion request (privacy feature).
export type DeletionOut = {
  deletes_on: string; // YYYY-MM-DD: removed for good on this day
  message: string;
};
