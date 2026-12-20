import { pgTable, uuid, text, timestamp } from "drizzle-orm/pg-core";
export const demos = pgTable("erp_previews", {
  id: uuid().primaryKey(),
  snapshot: text().notNull(),
  updated: timestamp().defaultNow(),
});
