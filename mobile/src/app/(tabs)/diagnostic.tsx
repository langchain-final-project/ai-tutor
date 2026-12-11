import { DiagnosticScreen } from '../../diagnostic/DiagnosticScreen';
import { useSession } from '../../auth/SessionProvider';
export default function DiagnosticRoute() { const {profile}=useSession(); return profile ? <DiagnosticScreen key={profile.user_id}/> : null; }
