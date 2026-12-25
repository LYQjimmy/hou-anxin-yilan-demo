import React from 'react';
import { createRoot } from 'react-dom/client';
import Patient from '../app/page';
import Hospital from '../app/hospital/page';
import Simulation from '../app/simulation/page';
import '../app/globals.css';

// Reuse the existing three pages. Only the delivery shell changes for Render.
const Page = window.location.pathname === '/hospital'
  ? Hospital : window.location.pathname === '/simulation' ? Simulation : Patient;
createRoot(document.getElementById('root')!).render(<React.StrictMode><Page /></React.StrictMode>);
