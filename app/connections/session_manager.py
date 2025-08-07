import subprocess
import threading
import time
import logging
from typing import List, Optional
from contextlib import contextmanager
from app.config import config

logger = logging.getLogger(__name__)

class PowerShellSession:
    def __init__(self):
        self.process = None
        self.last_used = time.time()
        self.lock = threading.Lock()
        self._initialize_session()

    def _initialize_session(self):
        try:
            # Use interactive PowerShell but with proper settings
            self.process = subprocess.Popen(
                ["powershell", "-NoLogo", "-NoProfile"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=0,  # Unbuffered
                universal_newlines=True
            )
            
            # Simple test to verify PowerShell is working
            logger.info("Testing PowerShell session...")
            test_cmd = "Write-Output 'READY'; Write-Output 'END_TEST'\n"
            self.process.stdin.write(test_cmd)
            self.process.stdin.flush()
            
            # Read the response with better logic
            ready_found = False
            end_found = False
            for _ in range(20):  # Try up to 20 times
                line = self.process.stdout.readline()
                if line:
                    line = line.strip()
                    logger.debug(f"Init read: '{line}'")
                    if 'READY' in line:
                        ready_found = True
                    if 'END_TEST' in line:
                        end_found = True
                        break
                time.sleep(0.1)
            
            if ready_found and end_found:
                logger.info("PowerShell session initialized successfully")
                return
            else:
                raise Exception(f"PowerShell session test failed - ready: {ready_found}, end: {end_found}")
                
        except Exception as e:
            logger.error(f"Session initialization failed: {str(e)}")
            self._cleanup()
            raise

    def _execute_command(self, command: str, expect_output: Optional[str] = None) -> List[str]:
        with self.lock:
            delimiter = f"END_{int(time.time())}"  # Simpler delimiter
            # Improved command execution with explicit output flushing
            full_cmd = f"{command}; Write-Output '{delimiter}'; [System.Console]::Out.Flush()"
            
            logger.info(f"Executing command with delimiter '{delimiter}': {command[:100]}...")
            
            try:
                self.process.stdin.write(full_cmd + "\n")
                self.process.stdin.flush()
                logger.info("Command sent to PowerShell process")
            except Exception as write_error:
                logger.error(f"Error writing to PowerShell process: {str(write_error)}")
                raise
            
            output = []
            max_iterations = 200  # Increased limit
            iterations = 0
            empty_reads = 0
            
            logger.info("Starting to read output...")
            while iterations < max_iterations:
                try:
                    # Use a shorter timeout for readline
                    line = self.process.stdout.readline()
                    if not line:  # EOF or no data
                        empty_reads += 1
                        if empty_reads > 10:  # Too many empty reads
                            logger.warning("Too many empty reads, breaking")
                            break
                        time.sleep(0.1)  # Brief pause before retrying
                        continue
                    
                    empty_reads = 0  # Reset counter
                    line = line.strip()
                    
                    if line:
                        logger.debug(f"Read line {iterations}: '{line[:100]}...'")
                    
                    if line == delimiter:
                        logger.info(f"Found delimiter after {iterations} iterations")
                        break
                    
                    # Filter out PowerShell prompts and empty lines
                    if line and not line.startswith("PS ") and line != "":
                        output.append(line)
                        
                    iterations += 1
                    
                except Exception as read_error:
                    logger.error(f"Error reading from PowerShell process: {str(read_error)}")
                    break
            
            if iterations >= max_iterations:
                logger.error(f"Max iterations ({max_iterations}) reached without finding delimiter '{delimiter}'")
                logger.error(f"Last few output lines: {output[-5:] if len(output) > 5 else output}")
                raise Exception(f"PowerShell command execution timed out after {max_iterations} iterations")
            
            logger.info(f"Command completed with {len(output)} output lines")
            if output:
                logger.debug(f"Sample output: {output[0][:100] if output[0] else 'Empty first line'}...")
            
            return output

    def _ensure_exchange_connection(self):
        """Ensure Exchange Online connection is established"""
        logger.info("Checking Exchange Online connection status...")
        
        # Test if already connected
        try:
            test_result = self._execute_command("Get-ConnectionInformation | Select-Object -First 1")
            if test_result and len(test_result) > 0:
                logger.info("Exchange Online connection already established")
                return
        except Exception as e:
            logger.info(f"No existing Exchange connection found: {str(e)}")
        
        # Connect to Exchange Online
        logger.info("Establishing new Exchange Online connection...")
        try:
            # Check if we have the required configuration
            if not all([config.app_id, config.cert_thumbprint, config.organization]):
                missing = []
                if not config.app_id: missing.append("app_id")
                if not config.cert_thumbprint: missing.append("cert_thumbprint") 
                if not config.organization: missing.append("organization")
                raise Exception(f"Missing required configuration: {', '.join(missing)}")
            
            connect_cmd = (
                f"Connect-ExchangeOnline -AppId '{config.app_id}' "
                f"-CertificateThumbprint '{config.cert_thumbprint}' "
                f"-Organization '{config.organization}' "
                "-ShowBanner:$false -ErrorAction Stop"
            )
            logger.info("Connecting to Exchange Online with certificate authentication...")
            result = self._execute_command(connect_cmd)
            
            # Verify the connection worked
            verify_result = self._execute_command("Get-ConnectionInformation | Select-Object -First 1")
            if verify_result and len(verify_result) > 0:
                logger.info("Exchange Online connection established and verified successfully")
            else:
                raise Exception("Connection command completed but verification failed")
                
        except Exception as e:
            logger.error(f"Failed to connect to Exchange Online: {str(e)}")
            # Log additional debug info
            logger.error(f"App ID configured: {bool(config.app_id)}")
            logger.error(f"Cert thumbprint configured: {bool(config.cert_thumbprint)}")
            logger.error(f"Organization configured: {bool(config.organization)}")
            raise Exception(f"Exchange Online connection failed: {str(e)}")

    def execute(self, ps_command: str, json_output: bool = True) -> str:
        try:
            self.last_used = time.time()
            logger.info(f"Executing PowerShell command: {ps_command}")
            
            # Detect if this is an Exchange Online command and ensure connection
            exchange_commands = [
                'get-exo', 'get-mailbox', 'get-recipient', 'get-user', 'get-msoluser',
                'connect-exchangeonline', 'get-distributiongroup', 'get-unifiedgroup',
                'get-mailcontact', 'get-managementscope', 'get-accepteddomain',
                'set-mailbox', 'new-mailbox', 'remove-mailbox'
            ]
            
            if any(cmd in ps_command.lower() for cmd in exchange_commands):
                logger.info("Exchange Online command detected, ensuring connection...")
                try:
                    self._ensure_exchange_connection()
                except Exception as conn_error:
                    logger.error(f"Failed to establish Exchange connection: {conn_error}")
                    return f"Error: Could not connect to Exchange Online - {str(conn_error)}"
            
            # Use a unique delimiter
            delimiter = f"END_COMMAND_{int(time.time())}"
            
            # Build the command with proper output handling
            if json_output:
                full_command = f"{ps_command} | ConvertTo-Json -Depth 10; Write-Output '{delimiter}'\n"
            else:
                full_command = f"{ps_command}; Write-Output '{delimiter}'\n"
            
            logger.info(f"Sending command with delimiter: {delimiter}")
            
            # Write command
            self.process.stdin.write(full_command)
            self.process.stdin.flush()
            
            # Read output until we find the delimiter
            output_lines = []
            start_time = time.time()
            timeout = 60  # Increased to 60 seconds for Exchange commands
            max_lines = 1000  # Prevent infinite loops
            line_count = 0
            
            while time.time() - start_time < timeout and line_count < max_lines:
                try:
                    line = self.process.stdout.readline()
                    if not line:  # No more data
                        time.sleep(0.1)
                        continue
                    
                    line = line.strip()
                    line_count += 1
                    
                    logger.debug(f"Read line {line_count}: '{line[:100]}...'")
                    
                    # Check for our delimiter
                    if line == delimiter:
                        logger.info(f"Found delimiter after {line_count} lines")
                        break
                    
                    # Skip PowerShell prompts and add real content
                    if line and not line.startswith("PS ") and line != "":
                        output_lines.append(line)
                        
                except Exception as e:
                    logger.error(f"Error reading output: {e}")
                    break
            
            if time.time() - start_time >= timeout:
                logger.error(f"Command timed out after {timeout} seconds")
                raise Exception(f"Command execution timed out after {timeout} seconds")
            
            if line_count >= max_lines:
                logger.error(f"Reached maximum line limit ({max_lines})")
                raise Exception(f"Command output exceeded maximum lines ({max_lines})")
            
            result = "\n".join(output_lines)
            logger.info(f"Command completed successfully, result length: {len(result)}")
            
            # Log a sample of the result for debugging
            if result:
                logger.debug(f"Result preview: {result[:200]}...")
            else:
                logger.warning("Command returned empty result - this might indicate an authentication or permission issue")
            
            return result
            
        except Exception as e:
            logger.error(f"Command execution failed: {str(e)}")
            raise

    def _cleanup(self):
        if self.process:
            try:
                self._execute_command("Disconnect-ExchangeOnline -Confirm:$false")
            except:
                pass
            finally:
                self.process.terminate()
                self.process = None

    def __del__(self):
        self._cleanup()

class SessionPool:
    def __init__(self):
        self.sessions: List[PowerShellSession] = []
        self.lock = threading.Lock()
        self.condition = threading.Condition(self.lock)

    @contextmanager
    def get_session(self) -> PowerShellSession:
        session = None
        try:
            session = self._acquire_session()
            yield session
        finally:
            if session:
                self._release_session(session)

    def _acquire_session(self) -> PowerShellSession:
        with self.condition:
            for session in self.sessions:
                if session.process and session.process.poll() is None:
                    return session

            if len(self.sessions) < config.max_sessions:
                new_session = PowerShellSession()
                self.sessions.append(new_session)
                return new_session

            self.condition.wait(timeout=30)
            return self._acquire_session()

    def _release_session(self, session: PowerShellSession):
        with self.condition:
            self.condition.notify()

    def cleanup(self):
        with self.lock:
            for session in self.sessions:
                session._cleanup()
            self.sessions.clear()

session_pool = SessionPool()