import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource-variable/plus-jakarta-sans';
import './styles/tokens.css';
import './styles/global.css';
import './styles/auth.css';
import './styles/chat.css';
import './styles/admin.css';
import './styles/account.css';
import App from './App';
import AppErrorBoundary from './components/common/AppErrorBoundary';

// Keep shared styles/font at the entry point and contain render failures outside all providers.
createRoot(document.getElementById('root')).render(<StrictMode><AppErrorBoundary><App /></AppErrorBoundary></StrictMode>);
