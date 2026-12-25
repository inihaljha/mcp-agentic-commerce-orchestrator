import "./style.css";
export const metadata = {
  title: "Twiggy Genie · Food assistant",
  description: "Find a meal and order with Genie.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
