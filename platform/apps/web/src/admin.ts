// The client admin's pages as one lazy chunk (Shell.tsx): split page by page, the shared pieces
// they use would move into chunks of their own and the first load would grow.
export { Attention } from "./Attention";
export { Bulk } from "./Bulk";
export { ChangeRequests } from "./ChangeRequests";
export { Holidays } from "./Holidays";
export { Import } from "./Import";
export { Lists } from "./Lists";
export { People } from "./People";
