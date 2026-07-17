on run
    set helperPath to POSIX path of (path to library folder from user domain) & "Application Support/CMUX Android Connector/cmux_pairing_gateway.py"
    try
        set pythonPath to do shell script "PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin; command -v python3"
        set pinText to do shell script quoted form of pythonPath & " " & quoted form of helperPath & " rotate"
        display dialog pinText & return & return & "Enter this PIN in the Android connector. The CMUX QR code fills the Mac route separately." with title "CMUX Android Connector" buttons {"OK"} default button "OK"
    on error errorText
        display alert "CMUX Android Connector" message "Could not generate a pairing PIN. Confirm that Tailscale and the connector helper are running." & return & return & errorText as critical buttons {"OK"} default button "OK"
    end try
end run
