/** Speech in and out using the browser's own Web Speech API. Input needs Chrome, Edge or Safari. */

const Recognition =
  (window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition ?? null;

export const canListen = Boolean(Recognition);

/** Listen for one sentence. Returns a function that stops listening. */
export function listen(
  onText: (text: string, final: boolean) => void,
  onEnd: (error?: string) => void,
): () => void {
  const recognition = new Recognition();
  recognition.lang = "en-IN"; // also handles Hinglish spoken in Latin-script words
  recognition.interimResults = true;
  let error: string | undefined;
  recognition.onresult = (e: any) => {
    const result = e.results[e.results.length - 1];
    onText(result[0].transcript, result.isFinal);
  };
  recognition.onerror = (e: any) => {
    error =
      e.error === "not-allowed"
        ? "Allow microphone access to speak your order."
        : "I didn't catch that. Try again or type it.";
  };
  recognition.onend = () => onEnd(error);
  recognition.start();
  return () => recognition.stop();
}

export function speak(text: string) {
  if (!("speechSynthesis" in window)) return;
  const utterance = new SpeechSynthesisUtterance(text.replace(/\*\*/g, "").replace(/₹\s?/g, "rupees "));
  utterance.lang = /[\u0900-\u097F]/.test(text) ? "hi-IN" : "en-IN";
  speechSynthesis.cancel();
  speechSynthesis.speak(utterance);
}

export const stopSpeaking = () => "speechSynthesis" in window && speechSynthesis.cancel();
