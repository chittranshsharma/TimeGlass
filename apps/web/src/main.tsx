import React, { Component, type ReactNode } from 'react';
import ReactDOM from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import '@fontsource-variable/public-sans';
import '@fontsource-variable/jetbrains-mono';
import './styles.css';
import { App } from './App';

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 3000 } } });
class ApplicationBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? <main className="empty"><h1>This investigation could not be displayed.</h1><p>Reload the workspace to recover. Your stored capsules are not changed by this display error.</p><button className="button primary" onClick={() => window.location.reload()}>Reload workspace</button></main> : this.props.children; }
}
ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><ApplicationBoundary><QueryClientProvider client={queryClient}><App /></QueryClientProvider></ApplicationBoundary></React.StrictMode>);
