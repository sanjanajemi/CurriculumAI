import { BrowserRouter } from 'react-router-dom';
import { MotionConfig } from 'framer-motion';
import AuthProvider from './context/AuthProvider';
import RegistrationProvider from './context/RegistrationProvider';
import Startup from './components/layout/Startup';
import AppRoutes from './routes/AppRoutes';

/**
 * Compose the browser router, reduced-motion policy and app-wide state providers.
 * AuthProvider owns verified identity, RegistrationProvider owns transient signup progress,
 * and Startup covers already-mounted routes with the one-session visual opening.
 */
export default function App() {
  return <MotionConfig reducedMotion="user"><BrowserRouter><AuthProvider><RegistrationProvider><Startup><AppRoutes /></Startup></RegistrationProvider></AuthProvider></BrowserRouter></MotionConfig>;
}
