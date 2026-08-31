"use client";

import { useState, useRef, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardHeader, CardTitle, CardContent, CardFooter } from "@/components/ui/card";
import { Send } from "lucide-react";

export default function Home() {
  const [messages, setMessages] = useState<{ role: string; content: string }[]>([
    { role: "agent", content: "Hi! Let's set up your payment plan. What amount are you looking to cap at?" }
  ]);
  const [input, setInput] = useState("");
  const [logs, setLogs] = useState<{ ts: number; source: string; payload: any }[]>([]);
  const [planStatus, setPlanStatus] = useState<"DRAFT" | "PENDING_APPROVAL" | "APPROVED">("DRAFT");
  const [humanSummary, setHumanSummary] = useState("");
  const ws = useRef<WebSocket | null>(null);

  useEffect(() => {
    // Connect to WebSocket on mount
    ws.current = new WebSocket("ws://localhost:8000/ws/console");
    ws.current.onmessage = (event) => {
      const data = JSON.parse(event.data);
      setLogs((prev) => [...prev, data]);
    };
    return () => {
      ws.current?.close();
    };
  }, []);
  
  const handleSend = async () => {
    if (!input.trim()) return;
    
    setMessages((prev) => [...prev, { role: "user", content: input }]);
    const currentInput = input;
    setInput("");

    // Call backend API (Mocked for now until backend is fully hooked up to DB/Redis)
    setTimeout(() => {
      setMessages((prev) => [...prev, { role: "agent", content: "Got it. I'll set the amount to 1000 INR. Do you prefer usage-based billing?" }]);
      // Simulate getting a pending plan
      if (currentInput.toLowerCase().includes("yes")) {
        setPlanStatus("PENDING_APPROVAL");
        setHumanSummary("This plan allows us to debit up to ₹1,000 based on usage over the next 30 days.");
      }
    }, 1000);
  };

  const handleApprove = () => {
    setPlanStatus("APPROVED");
    // Emit log event
    setLogs((prev) => [...prev, {
      ts: Date.now(),
      source: "mcp_bridge",
      payload: {
        tool: "create_mandate",
        request: {
          amount_cap_paise: 100000,
          idempotency_key: "e4d909c2-901e-450f-b258-201a08460627"
        },
        response: {
          mandate_id: "mandate_123",
          status: "created"
        }
      }
    }]);
  };

  return (
    <div className="flex h-screen w-full bg-slate-950 text-slate-50 overflow-hidden">
      {/* Left: Chat & Negotiation */}
      <div className="w-1/2 p-6 flex flex-col border-r border-slate-800">
        <h1 className="text-2xl font-bold mb-6">Negotiation Agent</h1>
        
        <div className="flex-1 overflow-y-auto space-y-4 mb-4">
          {messages.map((m, i) => (
            <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div className={`p-3 rounded-lg max-w-[80%] ${m.role === 'user' ? 'bg-blue-600' : 'bg-slate-800'}`}>
                {m.content}
              </div>
            </div>
          ))}
        </div>

        {planStatus === "PENDING_APPROVAL" && (
          <Card className="mb-4 bg-slate-900 border-yellow-600/50">
            <CardHeader>
              <CardTitle className="text-yellow-500">Action Required: Conscious Pause</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-sm">{humanSummary}</p>
            </CardContent>
            <CardFooter className="flex justify-end space-x-2">
              <Button variant="outline" onClick={() => setPlanStatus("DRAFT")}>Reject</Button>
              <Button onClick={handleApprove} className="bg-yellow-600 hover:bg-yellow-700">Approve Plan</Button>
            </CardFooter>
          </Card>
        )}

        <div className="flex gap-2">
          <Input 
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleSend()}
            placeholder="Type your message..."
            className="bg-slate-900 border-slate-700"
            disabled={planStatus === "PENDING_APPROVAL"}
          />
          <Button onClick={handleSend} disabled={planStatus === "PENDING_APPROVAL"}>
            <Send className="w-4 h-4" />
          </Button>
        </div>
      </div>

      {/* Right: Dev Console */}
      <div className="w-1/2 p-6 flex flex-col bg-black">
        <h2 className="text-xl font-mono text-green-500 mb-6">Developer Console</h2>
        <div className="flex-1 overflow-y-auto space-y-4 font-mono text-sm">
          {logs.length === 0 ? (
            <div className="text-slate-500 italic">Waiting for events...</div>
          ) : (
            logs.map((log, i) => (
              <div key={i} className="bg-slate-900 p-4 rounded border border-slate-800">
                <div className="flex justify-between text-xs text-slate-400 mb-2">
                  <span>[{new Date(log.ts).toISOString()}]</span>
                  <span>{log.source}</span>
                </div>
                <pre className="text-green-400 overflow-x-auto">
                  {JSON.stringify(log.payload, null, 2)}
                </pre>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
