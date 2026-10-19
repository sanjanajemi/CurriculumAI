import { BrowserRouter } from 'react-router-dom';
import { MotionConfig } from 'framer-motion';
import AuthProvider from './context/AuthProvider';
import RegistrationProvider from './context/RegistrationProvider';
import Startup from './components/layout/Startup';
import AppRoutes from './routes/AppRoutes';

/** Share verified identity and transient registration progress across routed screens. */
export default function App() {
  return <MotionConfig reducedMotion="user"><BrowserRouter><AuthProvider><RegistrationProvider><Startup><AppRoutes /></Startup></RegistrationProvider></AuthProvider></BrowserRouter></MotionConfig>;
}
