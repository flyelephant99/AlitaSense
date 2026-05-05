import Chat from "@/components/Chat";
import Sidebar from "@/components/Sidebar";
import TopBar from "@/components/TopBar";

export default function Home() {
  return (
    <div className="flex min-h-screen relative z-10">
      <Sidebar />
      <main className="flex-1 flex flex-col min-w-0">
        <TopBar />
        <Chat />
      </main>
    </div>
  );
}
