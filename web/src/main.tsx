import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createHashRouter, RouterProvider, Navigate } from "react-router-dom";
import { EventPage } from "./EventPage";
import { AdminPage } from "./features/admin/Admin";
import { RulesPage } from "./features/rules/Rules";
import "./styles/theme.css";
import "./styles/motion.css";
const client = new QueryClient({
  defaultOptions: { queries: { staleTime: 60000, retry: 1 } },
});
const router = createHashRouter([
  { path: "/", element: <EventPage page="home" /> },
  { path: "/hall", element: <EventPage page="hall" /> },
  { path: "/flow", element: <EventPage page="flow" /> },
  { path: "/rank", element: <EventPage page="rank" /> },
  { path: "/me", element: <EventPage page="me" /> },
  { path: "/rules", element: <RulesPage /> },
  { path: "/admin", element: <AdminPage /> },
  { path: "*", element: <Navigate to="/" replace /> },
]);
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <RouterProvider router={router} />
  </QueryClientProvider>,
);
