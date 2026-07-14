#!/bin/bash
# Resuelve symlinks (ej. el acceso directo del Desktop) para hallar la
# carpeta real del proyecto, no la del symlink.
SOURCE="${BASH_SOURCE[0]}"
while [ -h "$SOURCE" ]; do
    DIR="$(cd -P "$(dirname "$SOURCE")" >/dev/null 2>&1 && pwd)"
    SOURCE="$(readlink "$SOURCE")"
    [[ "$SOURCE" != /* ]] && SOURCE="$DIR/$SOURCE"
done
cd "$(cd -P "$(dirname "$SOURCE")" >/dev/null 2>&1 && pwd)"

echo "============================================================"
echo "           CERTIFICACION QA AUTOMATICA"
echo "============================================================"
echo ""

# Activar entorno virtual si existe
if [ -d ".venv" ]; then
    source .venv/bin/activate
fi

read -p "Ingrese el ID de la HU (ej: 407128): " HU

if [ -z "$HU" ]; then
    echo ""
    echo "ERROR: No ingreso ningun ID. Cierre y vuelva a intentar."
    echo ""
    read -p "Presione ENTER para salir..."
    exit 1
fi

read -p "Es una prueba? (s = prueba / Enter = oficial): " TEST

MODO=""
if [ "$TEST" = "s" ] || [ "$TEST" = "S" ]; then
    MODO="--test"
fi

echo ""
echo "------------------------------------------------------------"
echo " Ejecutando certificacion de la HU $HU $MODO"
echo " (puede tardar 1-2 minutos, no cierre esta ventana)"
echo "------------------------------------------------------------"
echo ""

python3 certificar.py "$HU" $MODO

echo ""
echo "============================================================"
echo "  Proceso finalizado. Revise los resultados y enlaces arriba."
echo "============================================================"
read -p "Presione ENTER para salir..."
