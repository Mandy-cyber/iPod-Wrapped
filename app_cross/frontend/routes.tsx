import { createHashRouter } from "react-router";
import HomePage from "./pages/home/home";

export const router = createHashRouter([
  {
    path: "/",
    element: <HomePage />,
  },
]);
