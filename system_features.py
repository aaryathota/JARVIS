"""
System Features Module - Restored
System-level features and utilities
"""

import os
import psutil
import platform

class SystemFeatures:
    def __init__(self):
        self.name = "System Features"
    
    def get_system_info(self):
        """Get system information"""
        info = {
            'os': platform.system(),
            'os_version': platform.version(),
            'processor': platform.processor(),
            'cpu_count': os.cpu_count(),
        }
        return info
    
    def get_resource_usage(self):
        """Get CPU and memory usage"""
        try:
            cpu_percent = psutil.cpu_percent(interval=1)
            memory = psutil.virtual_memory()
            
            return {
                'cpu_usage': cpu_percent,
                'memory_usage': memory.percent,
                'memory_available': memory.available / (1024**3)  # GB
            }
        except Exception as e:
            print(f"[SYSTEM ERROR] {e}")
            return None
    
    def get_disk_usage(self):
        """Get disk usage"""
        try:
            usage = psutil.disk_usage('/')
            return {
                'total': usage.total / (1024**3),  # GB
                'used': usage.used / (1024**3),
                'percent': usage.percent
            }
        except Exception as e:
            print(f"[DISK ERROR] {e}")
            return None
    
    def describe_system(self):
        """One spoken sentence about this PC"""
        usage = self.get_resource_usage() or {}
        build = int(platform.version().split(".")[-1]) if platform.system() == "Windows" else 0
        name = "Windows 11" if build >= 22000 else f"{platform.system()} {platform.release()}"
        return (f"{name}, {os.cpu_count()} processor threads. CPU is at "
                f"{usage.get('cpu_usage', 0):.0f} percent and memory at {usage.get('memory_usage', 0):.0f} percent.")

    def get_disk_space(self):
        d = self.get_disk_usage()
        return f"You have {d['total'] - d['used']:.0f} of {d['total']:.0f} gigabytes free." if d \
            else "I couldn't read the disk."

    def get_running_processes(self):
        """The five programs using the most memory"""
        use = {}
        for p in psutil.process_iter(["name", "memory_info"]):
            if p.info["memory_info"]:
                use[p.info["name"]] = use.get(p.info["name"], 0) + p.info["memory_info"].rss
        top = sorted(use.items(), key=lambda x: -x[1])[:5]
        return "Using the most memory: " + ", ".join(f"{n.removesuffix('.exe')} {b / 1024**3:.1f} gigabytes" for n, b in top) + "."

    def optimize_system(self):
        """Optimize system performance"""
        print("[SYSTEM] Running optimization...")
        # Optimization logic here
        return True
    
    def check_system_health(self):
        """Check overall system health"""
        health = {
            'cpu': psutil.cpu_percent(interval=1) < 80,
            'memory': psutil.virtual_memory().percent < 80,
            'disk': psutil.disk_usage('/').percent < 80,
        }
        return health

# Global system features instance
system_features = SystemFeatures()
