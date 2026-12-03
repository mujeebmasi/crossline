import type { Metadata } from 'next';
import { Bricolage_Grotesque, Inter, Noto_Sans_Telugu } from 'next/font/google';
import './globals.css';

// Same type as the other portfolio projects (Meet Translate): Inter for text,
// Bricolage Grotesque for headlines, Noto Sans Telugu for the callers' words.
const inter = Inter({ subsets: ['latin'], variable: '--font-inter' });
const display = Bricolage_Grotesque({ subsets: ['latin'], variable: '--font-bricolage' });
const telugu = Noto_Sans_Telugu({ subsets: ['telugu'], variable: '--font-telugu' });

export const metadata: Metadata = {
  title: 'Crossline: a live interpreter for AI-to-human phone hand-offs',
  description:
    'When a Bolna AI voice agent hands a Telugu-speaking caller to an English-speaking person, Crossline joins the call and translates both ways.',
};

export default function RootLayout({ children }: LayoutProps<'/'>) {
  return (
    <html lang="en" className={`${inter.variable} ${display.variable} ${telugu.variable}`}>
      <body className="min-h-screen font-sans antialiased">{children}</body>
    </html>
  );
}
